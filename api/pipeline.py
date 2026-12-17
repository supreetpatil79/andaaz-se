"""Job runner: stages are cached per job so an interrupted job resumes where it stopped."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from . import align, bedrock, compose, media, speech, store, vision
from .schema import FrameObs, Provenance, Recipe, Utterance, Word

PIPELINE_VERSION = "0.1.0"
log = logging.getLogger("andaaz")

MILESTONES = {
    "probe": "Checking the video",
    "speech": "Finding her words",
    "vision": "Checking the gestures",
    "align": "Linking the steps",
    "done": "Ready to cook",
}


def job_dir(job_id: str) -> Path:
    return store.DATA_DIR / "jobs" / job_id


def set_state(job_id: str, state: str, stage: str | None = None, error: str | None = None) -> None:
    with store.db() as c:
        c.execute("update jobs set state = ?, stage = coalesce(?, stage), error = ?, updated_at = ? where id = ?",
                  (state, stage, error, store.now(), job_id))


def run(job_id: str) -> None:
    d = job_dir(job_id)
    video = d / "input.mp4"
    ledger = bedrock.Ledger(job_id)
    try:
        set_state(job_id, "running", "probe")
        pr = media.probe(video)
        wav = d / "audio.wav"
        if not wav.exists():
            media.extract_audio(video, wav)

        set_state(job_id, "running", "speech")
        cached = store.stage_get(job_id, "speech")
        if cached is None:
            _, words, utts = speech.build_timeline(wav, pr.duration_ms, ledger, d)
            cached = {"words": [w.model_dump() for w in words], "utterances": [u.model_dump() for u in utts]}
            store.stage_put(job_id, "speech", cached)
        words = [Word(**w) for w in cached["words"]]
        utts = [Utterance(**u) for u in cached["utterances"]]

        set_state(job_id, "running", "vision")
        cached = store.stage_get(job_id, "vision")
        if cached is None:
            cuts = media.scene_changes(video, threshold=0.4)
            changes = media.scene_changes(video)
            times = vision.sample_times(pr.duration_ms, words, utts, changes)
            fdir = d / "frames"
            fdir.mkdir(exist_ok=True)
            paths = vision.extract(video, times, fdir)
            obs, failed = vision.observe(paths, ledger)
            cached = {"frames": [o.model_dump() for o in obs], "failed": failed, "cuts": cuts}
            store.stage_put(job_id, "vision", cached)
        frames = [FrameObs(**f) for f in cached["frames"]]
        cuts = cached["cuts"]

        set_state(job_id, "running", "align")
        matches, evs = align.ground(utts, words, frames, pr.duration_ms, cuts)
        steps, evidence, ingredients, questions = compose.compose(utts, words, frames, matches, evs,
                                                                  pr.duration_ms, cuts)
        with store.db() as c:
            row = c.execute("select media_sha256, language from jobs where id = ?", (job_id,)).fetchone()
        recipe = Recipe(
            job_id=job_id, title=None, excerpt=True, duration_ms=pr.duration_ms, steps=steps,
            evidence=evidence, ingredients=ingredients, questions=questions, utterances=utts,
            words=words, frames=frames,
            provenance=Provenance(pipeline_version=PIPELINE_VERSION, media_sha256=row["media_sha256"],
                                  language=row["language"],
                                  models={"speech": bedrock.SPEECH_MODEL, "vision": bedrock.VISION_MODEL},
                                  calls=ledger.calls, est_cost_usd=ledger.cost()))
        if cached.get("failed"):
            recipe.provenance.models["vision_partial"] = f"{len(cached['failed'])} frames unread"
        store.stage_put(job_id, "recipe", recipe.model_dump(mode="json"))
        set_state(job_id, "done", "done")
        log.info("job %s done: %d steps, %d live calls, $%.4f", job_id, len(steps), ledger.live_calls(), ledger.cost())
    except media.MediaError as e:
        set_state(job_id, "failed", error=str(e))
    except bedrock.BudgetExceeded as e:
        set_state(job_id, "failed", error=f"Stopped to protect the budget: {e}.")
    except Exception as e:  # noqa: BLE001 - recorded, never leaked raw to the client
        log.exception("job %s failed", job_id)
        set_state(job_id, "failed", error=f"Processing failed ({type(e).__name__}). You can retry.")


def delete(job_id: str) -> None:
    shutil.rmtree(job_dir(job_id), ignore_errors=True)
    with store.db() as c:
        for t in ("stages", "confirmations"):
            c.execute(f"delete from {t} where job_id = ?", (job_id,))
        c.execute("delete from jobs where id = ?", (job_id,))
