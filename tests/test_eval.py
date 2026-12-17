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
    assert rows[0]["source"] == "unknown" and rows[0]["grams"] is None and rows[0]["abs_error_g"] is None


def test_report_without_annotations_says_there_are_no_results():
    assert "no results" in score.report([])


def test_mae_is_zero_inside_the_valid_interval_and_measured_outside():
    words, u = say(HERO, 24_000)
    t = score.score_clip({"clip": "c", "cues": [CUE]}, recipe_for(words, u, hero_frames()))
    assert t["C"].abs_errors_ms == [0]
    assert t["B"].abs_errors_ms[0] > 3000  # the same-time frame is after the pour


def test_mae_uses_reference_moment_when_labelled():
    words, u = say(HERO, 24_000)
    t = score.score_clip({"clip": "c", "cues": [{**CUE, "reference_ms": 20_000}]}, recipe_for(words, u, hero_frames()))
    assert 0 < t["C"].abs_errors_ms[0] <= 2_500


def test_ingredient_precision_recall():
    words, u = say(HERO, 24_000)
    t = score.score_clip({"clip": "c", "cues": [], "ingredients": ["carrot", "milk", "ghee"]},
                         recipe_for(words, u, hero_frames()))
    assert (t["C"].ing_tp, t["C"].ing_fp, t["C"].ing_fn) == (2, 0, 1)
    assert (t["A"].ing_tp, t["A"].ing_fn) == (2, 1)


def test_contradiction_precision_recall():
    frames = pan(14_000, 21_000, "darker, glossy", ingredients=("grated carrots",)) + pour(21_000, 24_000)
    words, u = say("जब राजमा ऐसी हो जाए तब दूध डालना", 23_000)
    cue = {**CUE, "speech_ms": [23_000, 25_000]}
    t = score.score_clip({"clip": "c", "cues": [cue], "contradictions": ["aisi"]}, recipe_for(words, u, frames))
    assert (t["C"].con_tp, t["C"].con_fp, t["C"].con_fn) == (1, 0, 0)
    t = score.score_clip({"clip": "c", "cues": [cue], "contradictions": []}, recipe_for(words, u, frames))
    assert t["C"].con_fp == 1


def test_report_from_annotation_file(tmp_path):
    words, u = say(HERO, 24_000)
    (tmp_path / "r.json").write_text(json.dumps(recipe_for(words, u, hero_frames())))
    ann = {"clip": "fixture", "split": "tuning", "recipe": "r.json", "cues": [CUE]}
    (tmp_path / "a.json").write_text(json.dumps(ann))
    out = tmp_path / "report.md"
    score.main([str(tmp_path / "a.json"), "--out", str(out)])
    text = out.read_text()
    assert "| Temporal localisation accuracy (answerable cues) | 0/1 (0%) | 0/1 (0%) | 1/1 (100%) |" in text
    assert "No clips in this split" in text and "n/a" in text
