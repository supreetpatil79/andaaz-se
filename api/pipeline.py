"""Job runner. Each stage's result is stored per job, so a retry resumes after the last finished
stage, and model calls inside a stage are cached by input hash, so a partly finished stage does
not repeat the calls it already made."""

from __future__ import annotations

import json
import logging
import os
import shutil
import time
from pathlib import Path

from . import align, bedrock, compose, engine2, foods, lexicon, media, meaning, speech, speech2, store, vision, vision2
from . import storage, transitions
from .schema import FoodName, FrameObs, Provenance, Recipe, StageTrace, Utterance, Word

# Version the review policy too, so old automatic decisions cannot be cache hits.
REVIEW_VERSION = "2.1.0"
ENGINE = os.environ.get("ANDAAZ_ENGINE", transitions.VERSION)
if ENGINE not in ("0.5.4", engine2.VERSION, REVIEW_VERSION, transitions.VERSION):
    raise ValueError(f"Unsupported ANDAAZ_ENGINE: {ENGINE}")
V2 = ENGINE != "0.5.4"
PIPELINE_VERSION = ENGINE
log = logging.getLogger("andaaz")

MILESTONES = {
    "probe": "Checking the video",
    "speech": "Finding her words",
    "vision": "Checking the gestures",
    "align": "Linking the steps",
    "done": "Ready to cook",
}


def event(job_id: str, name: str, **fields) -> None:
    """One JSON line per event. Never includes transcripts, media paths or credentials."""
    log.info(json.dumps({"event": name, "job": job_id, **fields}))


def job_dir(job_id: str) -> Path:
    return store.DATA_DIR / "jobs" / job_id


def set_state(job_id: str, state: str, stage: str | None = None, error: str | None = None) -> None:
    with store.db() as c:
        c.execute("update jobs set state = ?, stage = coalesce(?, stage), error = ?, updated_at = ? where id = ?",
                  (state, stage, error, store.now(), job_id))
    event(job_id, "state", state=state, stage=stage, error=error)


class Stage:
    """Times a stage and returns its stored result if it already finished."""

    def __init__(self, job_id: str, name: str, traces: list[StageTrace]):
        self.job_id, self.name, self.traces = job_id, name, traces

    def run(self, fn):
        t = time.monotonic()
        cached = store.stage_get(self.job_id, self.name)
        result = cached if cached is not None else fn()
        if cached is None:
            store.stage_put(self.job_id, self.name, result)
        ms = int((time.monotonic() - t) * 1000)
        self.traces.append(StageTrace(name=self.name, ms=ms, cached=cached is not None))
        event(self.job_id, "stage", stage=self.name, ms=ms, cached=cached is not None)
        return result


def run(job_id: str) -> None:
    d = job_dir(job_id)
    video = d / "input.mp4"
    ledger = bedrock.Ledger(job_id)
    traces: list[StageTrace] = []
    started = time.monotonic()
    try:
        set_state(job_id, "running", "probe")
        pr = media.probe(video)
        wav = d / "audio.wav"
        if not wav.exists():
            media.extract_audio(video, wav)

        set_state(job_id, "running", "speech")

        def do_speech():
            _, words, utts = speech.build_timeline(wav, pr.duration_ms, ledger, d)
            return {"words": [w.model_dump() for w in words], "utterances": [u.model_dump() for u in utts]}

        sp = Stage(job_id, "speech", traces).run(do_speech)
        words = [Word(**w) for w in sp["words"]]
        utts = [Utterance(**u) for u in sp["utterances"]]

        set_state(job_id, "running", "vision")

        def do_vision():
            cuts = media.scene_changes(video, threshold=0.4)
            times = vision.sample_times(pr.duration_ms, words, utts, media.scene_changes(video))
            fdir = d / "frames"
            fdir.mkdir(exist_ok=True)
            mod = vision2 if V2 else vision
            obs, failed = mod.observe(vision.extract(video, times, fdir), ledger)
            if V2:
                vision2.assign_shots(obs, cuts)
            return {"frames": [o.model_dump() for o in obs], "failed": failed, "cuts": cuts}

        vi = Stage(job_id, "vision2" if V2 else "vision", traces).run(do_vision)
        frames = [FrameObs(**f) for f in vi["frames"]]
        if V2:
            alts = Stage(job_id, "speech_alt", traces).run(
                lambda: speech2.second_readings(utts, words, wav, pr.duration_ms, ledger))
            utts = [u.model_copy(update={"alternatives": [alts[u.id]]}) if u.id in alts else u for u in utts]

        set_state(job_id, "running", "align")
        meanings = Stage(job_id, "meaning", traces).run(lambda: meaning.translate(utts, ledger))
        names = [FoodName(**f) for f in Stage(job_id, "foods", traces).run(
            lambda: [f.model_dump() for f in foods.normalise(utts, frames, ledger)])]
        t = time.monotonic()
        if ENGINE == transitions.VERSION:
            steps, evidence, ingredients, questions = transitions.run(
                utts, words, frames, pr.duration_ms, names=names, meanings=meanings)
        elif V2:
            # The original second pass remains available for reproducing method D.
            verifier = (engine2.bedrock_verifier(video, d / "frames", pr.duration_ms, ledger)
                        if ENGINE == engine2.VERSION else None)
            steps, evidence, ingredients, questions = engine2.run(
                utts, words, frames, pr.duration_ms, names=names, meanings=meanings, verifier=verifier)
        else:
            with lexicon.using(names):
                matches, evs = align.ground(utts, words, frames, pr.duration_ms, vi["cuts"])
                steps, evidence, ingredients, questions = compose.compose(
                    utts, words, frames, matches, evs, pr.duration_ms, vi["cuts"], meanings=meanings)
        traces.append(StageTrace(name="align", ms=int((time.monotonic() - t) * 1000), cached=False))

        notes = []
        if not utts:
            notes.append("No speech was found. Andaaz Se needs the cook talking while she cooks.")
        elif not steps:
            notes.append("She spoke, but we found no cooking instruction in what was said.")
        if vi["failed"]:
            notes.append(f"{len(vi['failed'])} of {len(vi['failed']) + len(frames)} frames could not be read; "
                         "steps near them may ask for confirmation.")

        with store.db() as c:
            row = c.execute("select media_sha256, language from jobs where id = ?", (job_id,)).fetchone()
        recipe = Recipe(
            job_id=job_id, title=None, excerpt=True, duration_ms=pr.duration_ms, steps=steps,
            evidence=evidence, ingredients=ingredients, questions=questions, utterances=utts,
            words=words, frames=frames, notes=notes, foods=names,
            provenance=Provenance(pipeline_version=PIPELINE_VERSION, media_sha256=row["media_sha256"],
                                  language=row["language"],
                                  models={"speech": bedrock.SPEECH_MODEL, "vision": bedrock.VISION_MODEL,
                                          "meaning": bedrock.TEXT_MODEL, "foods": bedrock.TEXT_MODEL,
                                          **({"vision_prompt": vision2.PROMPT_VERSION} if V2 else {}),
                                          **({"verify": bedrock.VISION_MODEL} if ENGINE == engine2.VERSION else {})},
                                  calls=ledger.calls, est_cost_usd=ledger.cost(), stages=traces,
                                  latency_ms=int((time.monotonic() - started) * 1000)))
        store.stage_put(job_id, "recipe", recipe.model_dump(mode="json"))
        if storage.enabled():
            try:
                store.stage_put(job_id, "s3", {"files": storage.upload_job(job_id, d)})
            except Exception:  # noqa: BLE001 - media is still served from disk
                log.exception("job %s: S3 upload failed", job_id)
        set_state(job_id, "done", "done")
        event(job_id, "done", steps=len(steps), live_calls=ledger.live_calls(), cost_usd=ledger.cost(),
              latency_ms=recipe.provenance.latency_ms)
    except media.MediaError as e:
        set_state(job_id, "failed", error=str(e))
    except bedrock.BudgetExceeded as e:
        set_state(job_id, "failed", error=f"Stopped to protect the budget: {e}.")
    except Exception as e:  # noqa: BLE001 - recorded, never leaked raw to the client
        log.exception("job %s failed", job_id)
        set_state(job_id, "failed", error=f"Processing failed ({type(e).__name__}). You can retry.")


def delete(job_id: str) -> None:
    if storage.enabled():
        try:
            storage.delete_job(job_id)
        except Exception:  # noqa: BLE001 - the bucket lifecycle rule expires it anyway
            log.exception("job %s: S3 delete failed", job_id)
    shutil.rmtree(job_dir(job_id), ignore_errors=True)
    with store.db() as c:
        for t in ("stages", "answers"):
            c.execute(f"delete from {t} where job_id = ?", (job_id,))
        c.execute("delete from jobs where id = ?", (job_id,))


def purge_older_than(days: int, keep: str | None = None) -> int:
    """Delete jobs (and their media) last updated more than `days` ago, except `keep`. Returns the count."""
    from datetime import datetime, timedelta, timezone
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
    with store.db() as c:
        ids = [r["id"] for r in c.execute("select id from jobs where updated_at < ?", (cutoff,)) if r["id"] != keep]
    for i in ids:
        delete(i)
    return len(ids)
