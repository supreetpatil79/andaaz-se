"""SQLite persistence: jobs, stage results and the model-call cache."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path

DATA_DIR = Path(os.environ.get("ANDAAZ_DATA", Path(__file__).resolve().parents[1] / "data"))
DB_PATH = DATA_DIR / "andaaz.db"
_lock = threading.Lock()

SCHEMA = """
create table if not exists jobs (
  id text primary key,
  media_sha256 text not null,
  language text not null,
  pipeline_key text not null,
  state text not null,            -- queued | running | done | failed | interrupted
  stage text,
  error text,
  created_at text not null,
  updated_at text not null
);
create index if not exists jobs_key on jobs(media_sha256, language, pipeline_key);
create table if not exists stages (
  job_id text not null, name text not null, result text not null,
  primary key (job_id, name)
);
create table if not exists cache (key text primary key, value text not null);
create table if not exists spend (day text primary key, usd real not null);
create table if not exists answers (
  job_id text not null, question_id text not null, status text not null,
  value text, at text not null, primary key (job_id, question_id)
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def db():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with _lock:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        try:
            conn.executescript(SCHEMA)
            yield conn
            conn.commit()
        finally:
            conn.close()


_bypass = ContextVar("bypass_model_cache", default=False)


@contextmanager
def uncached():
    """Keep a live check out of the model cache without bypassing spend accounting."""
    token = _bypass.set(True)
    try:
        yield
    finally:
        _bypass.reset(token)


def cache_get(key: str) -> dict | None:
    if _bypass.get():
        return None
    with db() as c:
        row = c.execute("select value from cache where key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else None


def cache_put(key: str, value: dict) -> None:
    if _bypass.get():
        return
    with db() as c:
        c.execute("insert or replace into cache(key, value) values (?, ?)", (key, json.dumps(value, ensure_ascii=False)))


def stage_get(job_id: str, name: str):
    with db() as c:
        row = c.execute("select result from stages where job_id = ? and name = ?", (job_id, name)).fetchone()
    return json.loads(row["result"]) if row else None


def stage_put(job_id: str, name: str, result) -> None:
    with db() as c:
        c.execute("insert or replace into stages(job_id, name, result) values (?, ?, ?)",
                  (job_id, name, json.dumps(result, ensure_ascii=False)))
