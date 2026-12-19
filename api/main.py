"""HTTP API. Binds to 127.0.0.1; CORS limited to the local web app."""

from __future__ import annotations

import logging
import os
import re
import shutil
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse, Response
from pydantic import BaseModel

from . import compose, compose2, media, pipeline, storage, store
from .schema import Recipe

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
ORIGINS = os.environ.get("WEB_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
_ID = re.compile(r"^[a-f0-9]{32}$")
_FRAME = re.compile(r"^f\d{6}$")

@asynccontextmanager
async def lifespan(app: FastAPI):
    recover()
    yield


app = FastAPI(title="Andaaz Se", version=pipeline.PIPELINE_VERSION, lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_methods=["GET", "POST", "DELETE"],
                   allow_headers=["content-type"])
worker = ThreadPoolExecutor(max_workers=1)
_submit_lock = threading.Lock()


def _job(job_id: str):
    if not _ID.match(job_id):
        raise HTTPException(404, "No such job.")
    with store.db() as c:
        row = c.execute("select * from jobs where id = ?", (job_id,)).fetchone()
    if not row:
        raise HTTPException(404, "No such job.")
    return row


RETENTION_DAYS = int(os.environ.get("RETENTION_DAYS", "7"))
# A finished job shown to visitors as an example: never purged and read-only.
SAMPLE_JOB = os.environ.get("ANDAAZ_SAMPLE_JOB") or None


def _writable(job_id: str) -> None:
    if job_id == SAMPLE_JOB:
        raise HTTPException(403, "This is the shared example. Upload your own video to answer or change it.")


def recover() -> None:
    with store.db() as c:
        c.execute("update jobs set state = 'interrupted', updated_at = ? where state in ('queued','running')",
                  (store.now(),))
    purged = pipeline.purge_older_than(RETENTION_DAYS, keep=SAMPLE_JOB)
    pipeline.event("-", "startup", purged_jobs=purged, retention_days=RETENTION_DAYS)


@app.get("/sample")
def sample():
    if not SAMPLE_JOB:
        raise HTTPException(404, "No example is configured.")
    return {"id": SAMPLE_JOB}


@app.get("/health")
def health():
    return {"ok": True, "version": pipeline.PIPELINE_VERSION}


@app.post("/jobs", status_code=202)
async def create_job(request: Request, video: UploadFile = File(...), language: str = Form("hi")):
    if language not in ("hi", "en"):
        raise HTTPException(422, "Language must be hi or en.")
    length = int(request.headers.get("content-length") or 0)
    if length > media.MAX_BYTES + 1_000_000:
        raise HTTPException(413, "The video is larger than 60 MB.")
    pipeline.purge_older_than(RETENTION_DAYS, keep=SAMPLE_JOB)  # a long-running server never restarts to purge
    job_id = uuid.uuid4().hex
    d = pipeline.job_dir(job_id)
    d.mkdir(parents=True)
    dest = d / "input.mp4"
    size = 0
    with dest.open("wb") as f:
        while chunk := await video.read(1 << 20):
            size += len(chunk)
            if size > media.MAX_BYTES:
                pipeline.delete(job_id)
                raise HTTPException(413, "The video is larger than 60 MB.")
            f.write(chunk)
    try:
        media.probe(dest)
    except media.MediaError as e:
        pipeline.delete(job_id)
        raise HTTPException(422, str(e))
    digest = media.sha256(dest)
    key = f"{pipeline.PIPELINE_VERSION}"
    with _submit_lock, store.db() as c:
        # Idempotent: the same bytes, language and pipeline version map to one job, whether it is
        # finished or still in progress. Failed jobs are not reused; retry them instead.
        prev = c.execute("select id, state from jobs where media_sha256 = ? and language = ? and pipeline_key = ? "
                         "and state in ('done','queued','running') order by created_at desc limit 1",
                         (digest, language, key)).fetchone()
        if prev:
            shutil.rmtree(d, ignore_errors=True)
            return {"id": prev["id"], "state": prev["state"], "reused": True}
        c.execute("insert into jobs values (?,?,?,?,?,?,?,?,?)",
                  (job_id, digest, language, key, "queued", None, None, store.now(), store.now()))
    worker.submit(pipeline.run, job_id)
    return {"id": job_id, "state": "queued", "reused": False}


@app.get("/jobs/{job_id}")
def get_job(job_id: str):
    row = _job(job_id)
    out = {"id": job_id, "state": row["state"], "stage": row["stage"],
           "milestone": pipeline.MILESTONES.get(row["stage"] or "", None), "error": row["error"]}
    if row["state"] == "done":
        recipe = Recipe(**store.stage_get(job_id, "recipe"))
        with store.db() as c:
            answers = {r["question_id"]: dict(r) for r in c.execute("select * from answers where job_id = ?", (job_id,))}
        v1 = recipe.provenance.pipeline_version.startswith("0.")
        if v1:
            compose.apply_answers(recipe.evidence, recipe.steps, recipe.ingredients, recipe.questions, answers)
        else:
            compose2.apply_answers(recipe.evidence, recipe.steps, recipe.ingredients, recipe.questions,
                                   answers, duration_ms=recipe.duration_ms)
        out["recipe"] = recipe.model_dump(mode="json")
        out["answers"] = {k: {"status": v["status"], "value": v["value"], "at": v["at"]} for k, v in answers.items()}
    return out


@app.post("/jobs/{job_id}/retry", status_code=202)
def retry(job_id: str):
    _writable(job_id)
    row = _job(job_id)
    if row["pipeline_key"] != pipeline.PIPELINE_VERSION:
        raise HTTPException(409, "This job used a different engine. Choose the video again to start a new job.")
    if row["state"] not in ("failed", "interrupted"):
        raise HTTPException(409, "Only failed or interrupted jobs can be retried.")
    pipeline.set_state(job_id, "queued")
    worker.submit(pipeline.run, job_id)
    return {"id": job_id, "state": "queued"}


class AnswerIn(BaseModel):
    question_id: str
    status: Literal["family_confirmed", "family_corrected"]
    value: str | None = None


@app.post("/jobs/{job_id}/answers")
def answer(job_id: str, body: AnswerIn):
    _writable(job_id)
    _job(job_id)
    recipe = store.stage_get(job_id, "recipe")
    q = next((q for q in (recipe or {}).get("questions", []) if q["id"] == body.question_id), None)
    if q is None:
        raise HTTPException(404, "No such question.")
    value = (body.value or "").strip()[:200] or None
    if value is None and (body.status == "family_corrected" or q["kind"] in ("conflict", "omission")
                          or (q["kind"] == "cue" and not q.get("frame_id"))):
        raise HTTPException(422, "Please provide the cook's answer.")
    if q["kind"] == "quantity" and value is None:
        raise HTTPException(422, "Please write the amount.")
    if q["kind"] == "cue" and q.get("review_frames") and body.status == "family_confirmed":
        if value not in q["review_frames"]:
            raise HTTPException(422, "Pick a frame from the available video.")
    if q["kind"] == "choose":
        if value != "none" and value not in (q.get("options") or []) + (q.get("review_frames") or []):
            raise HTTPException(422, "Pick one of the offered moments.")
        if (value == "none") != (body.status == "family_corrected"):
            raise HTTPException(422, "Confirm a moment or decline all of them.")
    with store.db() as c:
        c.execute("insert or replace into answers values (?,?,?,?,?)",
                  (job_id, body.question_id, body.status, value, store.now()))
    return {"ok": True}


def _media(job_id: str, rel: str, media_type: str, missing: str):
    """Serve from S3 through a signed link when the job was copied there, else from disk."""
    # The example job outlives the bucket's 2-day expiry, so it is always served from disk.
    if (storage.enabled() and job_id != SAMPLE_JOB
            and rel in (store.stage_get(job_id, "s3") or {}).get("files", [])):
        return RedirectResponse(storage.signed_url(job_id, rel), status_code=307,
                                headers={"Cache-Control": "private, max-age=600"})
    path = pipeline.job_dir(job_id) / rel
    if not path.exists():
        raise HTTPException(404, missing)
    return FileResponse(path, media_type=media_type)  # Starlette serves Range requests


@app.get("/jobs/{job_id}/video")
def video(job_id: str):
    _job(job_id)
    return _media(job_id, "input.mp4", "video/mp4", "Video deleted.")


@app.get("/jobs/{job_id}/frames/{frame_id}")
def frame(job_id: str, frame_id: str):
    _job(job_id)
    if not _FRAME.match(frame_id):
        raise HTTPException(404, "No such frame.")
    return _media(job_id, f"frames/{frame_id}.jpg", "image/jpeg", "No such frame.")


@app.delete("/jobs/{job_id}", status_code=204)
def delete_job(job_id: str):
    _writable(job_id)
    _job(job_id)
    pipeline.delete(job_id)
    return Response(status_code=204)
