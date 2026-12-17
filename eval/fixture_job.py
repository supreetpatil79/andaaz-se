"""Create a local job from the hero alignment fixture, for UI checks only.

Observations are hand-built (tests/test_align.py), not model output; frames are taken from the
synthetic test-pattern clip. The recipe carries a note saying so.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api import align, compose, media, store  # noqa: E402
from api.schema import Provenance, Recipe  # noqa: E402
from tests.test_align import DUR, HERO, hero_frames, say  # noqa: E402

JOB = "f" * 32


def main() -> None:
    src = ROOT / "eval" / "synthetic" / "synthetic_speech_timing.mp4"
    d = store.DATA_DIR / "jobs" / JOB
    shutil.rmtree(d, ignore_errors=True)
    (d / "frames").mkdir(parents=True)
    video = d / "input.mp4"
    media_ms = 30_000
    shutil.copy(src, video)
    words, u = say(HERO, 24_000)
    frames = [f for f in hero_frames() if f.ms < media_ms]
    for f in frames:
        media.extract_frame(video, f.ms, d / "frames" / f"{f.id}.jpg")
    matches, evs = align.ground([u], words, frames, media_ms)
    steps, evidence, ingredients, questions = compose.compose([u], words, frames, matches, evs, media_ms, [],
                                                              meanings={u.id: "When the carrots become like this, then add the milk"})
    recipe = Recipe(job_id=JOB, title=None, excerpt=True, duration_ms=media_ms, steps=steps, evidence=evidence,
                    ingredients=ingredients, questions=questions, utterances=[u], words=words, frames=frames,
                    notes=["Fixture: hand-built observations over a test pattern, for checking the interface only."],
                    provenance=Provenance(pipeline_version="fixture", media_sha256="fixture", language="hi", models={}))
    with store.db() as c:
        c.execute("insert or replace into jobs values (?,?,?,?,?,?,?,?,?)",
                  (JOB, "fixture", "hi", "fixture", "done", "done", None, store.now(), store.now()))
    store.stage_put(JOB, "recipe", recipe.model_dump(mode="json"))
    print(JOB)


if __name__ == "__main__":
    main()
