"""Controlled test cases scored with the real harness.

    python -m eval.fixtures        # writes eval/fixtures/report.md

Each case is a hand-built set of timed words and frame observations (no media, no model calls)
run through the real alignment and composition code, with its own annotation. They test the
logic on the situations the brief names; they are not a measure of real-world accuracy and are
reported separately from eval/report.md.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api import align, compose  # noqa: E402
from api.schema import Provenance, Recipe  # noqa: E402
from eval import score  # noqa: E402
from tests.test_align import DUR, HERO, frame, hero_frames, pan, pour, say  # noqa: E402

OUT = ROOT / "eval" / "fixtures"


def case(name, text, at_ms, frames, cue, ingredients=None, contradictions=None):
    words, u = say(text, at_ms)
    matches, evs = align.ground([u], words, frames, DUR)
    steps, evidence, ings, questions = compose.compose([u], words, frames, matches, evs, DUR, [])
    recipe = Recipe(job_id=name, title=None, excerpt=True, duration_ms=DUR, steps=steps, evidence=evidence,
                    ingredients=ings, questions=questions, utterances=[u], words=words, frames=frames,
                    provenance=Provenance(pipeline_version="fixture", media_sha256=name, language="hi", models={}))
    ann = {"clip": name, "split": "fixture", "recipe": f"{name}.recipe.json", "cues": [cue]}
    if ingredients is not None:
        ann["ingredients"] = ingredients
    if contradictions is not None:
        ann["contradictions"] = contradictions
    return name, recipe.model_dump(mode="json"), ann


def cases():
    aisi = {"id": "aisi", "kind": "state_before_action", "answerable": True, "valid_ms": [17_500, 20_900]}
    yield case("delayed_speech", HERO, 24_000, hero_frames(), {**aisi, "speech_ms": [24_000, 26_800]},
               ["carrot", "milk"], [])
    yield case("speech_before_action", HERO, 15_000, hero_frames(), {**aisi, "speech_ms": [15_000, 17_800]},
               ["carrot", "milk"], [])
    yield case("pan_hidden_until_pour", HERO, 24_000,
               pan(12_000, 21_000, "unknown", vis=0.1, occluded=True) + pour(21_000, 25_000),
               {**aisi, "speech_ms": [24_000, 26_800], "answerable": False}, ["carrot", "milk"], [])
    yield case("misheard_ingredient", "जब राजमा ऐसी हो जाए तब दूध डालना", 23_000,
               pan(14_000, 21_000, "darker, glossy", ingredients=("grated carrots",)) + pour(21_000, 24_000),
               {**aisi, "valid_ms": [14_000, 20_900], "speech_ms": [23_000, 25_800]}, ["carrot", "milk"], ["aisi"])
    gesture = [frame(9_000 + i * 500, ingredients=("ghee",), action="showing a spoonful of ghee", state="spoon held up")
               for i in range(4)] + pan(11_000, 14_000, "ghee melting", ingredients=("ghee",))
    yield case("gesture_before_words", "पहले थोड़ा सा घी डालो", 12_000, gesture,
               {"id": "thoda", "kind": "amount", "answerable": True, "valid_ms": [9_000, 10_500],
                "speech_ms": [12_000, 13_750]}, ["ghee"], [])


def main() -> int:
    OUT.mkdir(exist_ok=True)
    paths = []
    for name, recipe, ann in cases():
        (OUT / f"{name}.recipe.json").write_text(json.dumps(recipe, ensure_ascii=False, indent=1), encoding="utf-8")
        p = OUT / f"{name}.json"
        p.write_text(json.dumps(ann, ensure_ascii=False, indent=1), encoding="utf-8")
        paths.append(str(p))
    return score.main(paths + ["--out", str(OUT / "report.md")])


if __name__ == "__main__":
    raise SystemExit(main())
