"""Bedrock access with a stage cache, a per-job request cap and a call log.

Bedrock is invoked in us-east-1: the account's plan does not allow Bedrock in ap-south-1.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import random
import time
from datetime import date
from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError, ConnectionError as BotoConnectionError, ReadTimeoutError

from . import store
from .schema import Call

REGION = os.environ.get("BEDROCK_REGION", "us-east-1")
SPEECH_MODEL = os.environ.get("SPEECH_MODEL", "mistral.voxtral-small-24b-2507")
VISION_MODEL = os.environ.get("VISION_MODEL", "us.amazon.nova-pro-v1:0")
TEXT_MODEL = os.environ.get("TEXT_MODEL", "us.amazon.nova-lite-v1:0")
MAX_CALLS_PER_JOB = int(os.environ.get("MAX_CALLS_PER_JOB", "160"))
MAX_DAILY_USD = float(os.environ.get("MAX_DAILY_USD", "2.00"))
RETRY_ATTEMPTS = 4
RETRY_BASE_S = 1.0
RETRYABLE_CODES = {"ThrottlingException", "ServiceUnavailableException", "ModelNotReadyException",
                   "InternalServerException", "ModelTimeoutException", "TooManyRequestsException"}
log = logging.getLogger("andaaz.bedrock")
_sleep = time.sleep  # replaced in tests

# USD per 1M tokens (input, output). Published on-demand prices; update if AWS changes them.
PRICES = {
    SPEECH_MODEL: (0.10, 0.30),
    "us.amazon.nova-pro-v1:0": (0.80, 3.20),
    "us.amazon.nova-lite-v1:0": (0.06, 0.24),
}


class BudgetExceeded(RuntimeError):
    pass


def spent_today() -> float:
    with store.db() as c:
        row = c.execute("select usd from spend where day = ?", (date.today().isoformat(),)).fetchone()
    return row["usd"] if row else 0.0


def _record_spend(usd: float) -> None:
    with store.db() as c:
        c.execute("insert into spend(day, usd) values (?, ?) on conflict(day) do update set usd = usd + ?",
                  (date.today().isoformat(), usd, usd))


def _retryable(e: Exception) -> bool:
    if isinstance(e, (BotoConnectionError, ReadTimeoutError)):
        return True
    return isinstance(e, ClientError) and e.response.get("Error", {}).get("Code") in RETRYABLE_CODES


def with_retry(fn, what: str):
    """Exponential backoff with full jitter on throttling, transient service and network errors."""
    for attempt in range(RETRY_ATTEMPTS):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            if attempt == RETRY_ATTEMPTS - 1 or not _retryable(e):
                raise
            delay = random.uniform(0, RETRY_BASE_S * 2 ** attempt)
            log.warning(json.dumps({"event": "retry", "call": what, "attempt": attempt + 1,
                                    "error": type(e).__name__, "sleep_s": round(delay, 2)}))
            _sleep(delay)


@lru_cache(maxsize=1)
def client():
    return boto3.client("bedrock-runtime", region_name=REGION,
                        config=Config(read_timeout=60, connect_timeout=5,
                                      retries={"max_attempts": 1, "mode": "standard"}))  # retries: with_retry


class Ledger:
    """Per-job record of every model call, cached or not."""

    def __init__(self, job_id: str):
        self.job_id = job_id
        self.calls: list[Call] = []

    def live_calls(self) -> int:
        return sum(1 for c in self.calls if not c.cached)

    def check(self) -> None:
        if self.live_calls() >= MAX_CALLS_PER_JOB:
            raise BudgetExceeded(f"request cap of {MAX_CALLS_PER_JOB} model calls reached")
        if spent_today() >= MAX_DAILY_USD:
            raise BudgetExceeded(f"daily spending limit of ${MAX_DAILY_USD:.2f} reached")

    def add(self, call: Call) -> None:
        self.calls.append(call)
        if not call.cached:
            pin, pout = PRICES.get(call.model, (0.0, 0.0))
            _record_spend(call.input_tokens / 1e6 * pin + call.output_tokens / 1e6 * pout)

    def cost(self) -> float:
        total = 0.0
        for c in self.calls:
            if c.cached:
                continue
            pin, pout = PRICES.get(c.model, (0.0, 0.0))
            total += c.input_tokens / 1e6 * pin + c.output_tokens / 1e6 * pout
        return round(total, 5)


def _key(*parts: str | bytes) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p if isinstance(p, bytes) else p.encode())
        h.update(b"\x00")
    return h.hexdigest()


def transcribe(audio_mp3: bytes, prompt: str, ledger: Ledger, stage: str) -> str:
    key = _key("speech", SPEECH_MODEL, prompt, audio_mp3)
    if (hit := store.cache_get(key)) is not None:
        ledger.add(Call(stage=stage, provider="bedrock", model=SPEECH_MODEL, latency_ms=0, cached=True))
        return hit["text"]
    ledger.check()
    body = {
        "messages": [{"role": "user", "content": [
            {"type": "input_audio", "input_audio": {"data": base64.b64encode(audio_mp3).decode(), "format": "mp3"}},
            {"type": "text", "text": prompt},
        ]}],
        "max_tokens": 400,
        "temperature": 0,
    }
    t = time.monotonic()
    resp = with_retry(lambda: json.loads(client().invoke_model(modelId=SPEECH_MODEL, body=json.dumps(body))["body"].read()),
                      "speech")
    usage = resp.get("usage") or {}
    text = (resp["choices"][0]["message"]["content"] or "").strip()
    ledger.add(Call(stage=stage, provider="bedrock", model=SPEECH_MODEL,
                    latency_ms=int((time.monotonic() - t) * 1000),
                    input_tokens=usage.get("prompt_tokens", 0), output_tokens=usage.get("completion_tokens", 0)))
    store.cache_put(key, {"text": text})
    return text


def converse_json(model: str, system: str, content: list[dict], ledger: Ledger, stage: str,
                  cache_parts: list[str | bytes], max_tokens: int = 2000) -> str:
    """Raw text of a Converse call (the caller validates JSON). Cached by inputs."""
    key = _key("converse", model, system, *cache_parts)
    if (hit := store.cache_get(key)) is not None:
        ledger.add(Call(stage=stage, provider="bedrock", model=model, latency_ms=0, cached=True))
        return hit["text"]
    ledger.check()
    t = time.monotonic()
    resp = with_retry(lambda: client().converse(modelId=model, system=[{"text": system}],
                                                messages=[{"role": "user", "content": content}],
                                                inferenceConfig={"maxTokens": max_tokens, "temperature": 0}),
                      stage)
    text = "".join(b.get("text", "") for b in resp["output"]["message"]["content"])
    usage = resp.get("usage") or {}
    ledger.add(Call(stage=stage, provider="bedrock", model=model,
                    latency_ms=int((time.monotonic() - t) * 1000),
                    input_tokens=usage.get("inputTokens", 0), output_tokens=usage.get("outputTokens", 0)))
    return text


def remember(model: str, system: str, cache_parts: list[str | bytes], text: str) -> None:
    """Cache a Converse result only after the caller has validated it."""
    store.cache_put(_key("converse", model, system, *cache_parts), {"text": text})
