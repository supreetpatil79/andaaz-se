"""The scorer is tested on fixture recipes built by the real pipeline functions; no metrics here
are results."""

import json

from api import align, compose
from api.schema import Recipe, Provenance
from eval import score
from tests.test_align import DUR, HERO, hero_frames, pan, pour, say


def recipe_for(words, u, frames) -> dict:
    matches, evs = align.ground([u], words, frames, DUR)
    steps, evidence, ingredients, questions = compose.compose([u], words, frames, matches, evs, DUR, [])
    return Recipe(job_id="x", title=None, excerpt=True, duration_ms=DUR, steps=steps, evidence=evidence,
                  ingredients=ingredients, questions=questions, utterances=[u], words=words, frames=frames,
                  provenance=Provenance(pipeline_version="t", media_sha256="0", language="hi", models={})
                  ).model_dump(mode="json")


CUE = {"id": "aisi", "kind": "state_before_action", "speech_ms": [24_000, 26_000],
       "answerable": True, "valid_ms": [17_500, 20_900]}


def test_delayed_speech_ours_correct_midpoint_wrong_transcript_abstains():
    words, u = say(HERO, 24_000)
    t = score.score_clip({"clip": "c", "cues": [CUE]}, recipe_for(words, u, hero_frames()))
    assert (t["A"].abstained, t["B"].wrong, t["C"].correct) == (1, 1, 1)


def test_unanswerable_cue_counts_confident_links_as_errors():
    frames = pan(12_000, 21_000, "unknown", vis=0.1, occluded=True) + pour(21_000, 25_000)
    words, u = say(HERO, 24_000)
    cue = {**CUE, "answerable": False}
    t = score.score_clip({"clip": "c", "cues": [cue]}, recipe_for(words, u, frames))
    assert t["C"].wrong_on_unanswerable == 0 and t["C"].abstained == 1
    assert t["B"].wrong_on_unanswerable == 1


def test_unknown_quantity_is_never_counted_as_a_measurement():
    words, u = say("थोड़ा सा घी डालो", 5_000)
    rows = score.quantities({"clip": "c", "quantities": [{"ingredient": "ghee", "said": "थोड़ा सा", "weighed_g": 18}]},
                            recipe_for(words, u, []))
    assert rows[0]["source"] == "unknown" and rows[0]["grams"] is None and not rows[0]["unsupported"]


def test_report_without_annotations_says_there_are_no_results():
    assert "no results" in score.report([])


def test_report_from_annotation_file(tmp_path):
    words, u = say(HERO, 24_000)
    (tmp_path / "r.json").write_text(json.dumps(recipe_for(words, u, hero_frames())))
    ann = {"clip": "fixture", "split": "tuning", "recipe": "r.json", "cues": [CUE]}
    (tmp_path / "a.json").write_text(json.dumps(ann))
    out = tmp_path / "report.md"
    score.main([str(tmp_path / "a.json"), "--out", str(out)])
    text = out.read_text()
    assert "| C. Temporal grounding (ours) | 1/1 (100%)" in text and "No clips in this split" in text
