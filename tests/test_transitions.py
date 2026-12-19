"""Conditional cue tests use synthetic observations, with no Bedrock calls."""
import pytest

from api import compose2, transitions
from .test_align import HERO, hero_frames, pan, pour, say
from .test_engine2 import fr


def run(frames, speech=24000, text=HERO):
    words, utterance = say(text, speech)
    return transitions.run([utterance], words, frames, 60_000)


@pytest.mark.parametrize("spoken", [13500, 15000, 20500, 24000, 28800])
def test_state_selection_is_invariant_to_speech_delay(spoken):
    frames = hero_frames()
    before = [f.model_dump() for f in frames]
    steps, ev, _, _ = run(list(reversed(frames)), spoken)
    assert ev[0].level == "verified"
    assert ev[0].visual.best_frame_id == "f020500"
    assert ev[0].visual.cue == "darker, glossy, spoon leaves a trail"
    assert ev[0].boundary.frame_id == "f021000"
    assert steps[0].clips.see_ms == (18000, 21000)
    assert ev[0].same_time_frame_id != ev[0].visual.best_frame_id or spoken == 20500
    assert [f.model_dump() for f in frames] == before


@pytest.mark.parametrize("frames", [
    pan(12000, 27000, "bright orange"),
    pan(12000, 21000, "unknown", vis=0.9, occluded=True) + pour(21000, 25000),
    pan(12000, 21000, "unknown", vis=0.2) + pour(21000, 25000),
    pan(12000, 16000, "glossy") + pour(21000, 25000),
    hero_frames() + pour(30000, 34000),
    [f for f in hero_frames() if f.ms >= 21000],
])
def test_no_false_link_or_suggestion_for_missing_evidence(frames):
    steps, ev, _, questions = run(frames)
    assert ev[0].level == "unresolved" and ev[0].candidates == []
    assert steps[0].clips.see_ms is None and ev[0].visual is None
    assert any(q.kind == "cue" for q in questions)


def test_other_recipe_and_arbitrary_times():
    frames = [fr(t, "stirring", ("onion",), state="golden, translucent") for t in (2300, 3000, 3700)]
    frames += [fr(t, "pouring water", ("water",)) for t in (4000, 4750)]
    _, ev, _, _ = run(frames, 5800, "जब प्याज़ ऐसी हो जाए तब पानी डालना")
    assert ev[0].level == "verified" and ev[0].visual.best_frame_id == "f003700"
    assert ev[0].boundary.ms == 4000


def test_cut_or_single_observation_requires_family_and_limits_browsing():
    frames = hero_frames()
    for frame in frames:
        frame.shot = int(frame.ms >= 21000)
    steps, ev, ingredients, qs = run(frames)
    assert ev[0].level == "suggested"
    q = next(q for q in qs if q.kind == "choose")
    assert q.review_frames and all(int(fid[1:]) < 21000 for fid in q.review_frames)
    assert "f020000" not in q.options and "f020000" in q.review_frames
    answer = {"value": "f020000", "at": "now", "status": "family_confirmed"}
    compose2.apply_answers(ev, steps, ingredients, qs, {q.id: answer}, duration_ms=60000)
    assert ev[0].level == "suggested" and ev[0].visual.best_frame_id == answer["value"]
    assert steps[0].clips.see_ms[1] <= 21000
    assert steps[0].status == "linked"


def test_duplicate_frames_cannot_supply_two_sightings():
    frames = hero_frames()
    _, ev, _, _ = run([f for f in frames if f.ms <= 21000] + [frames[-4]])
    assert ev[0].level != "verified"


def test_unknown_object_is_not_verified_just_because_pan_is_visible():
    frames = hero_frames()
    for frame in frames:
        if frame.ms < 21000:
            frame.ingredients = []
    _, ev, _, _ = run(frames)
    assert ev[0].level != "verified" and not ev[0].visual


def test_wrong_addition_never_acts_as_a_milk_pour():
    frames = hero_frames()
    for f in frames:
        if f.ms >= 21000:
            f.action = "pouring water"
    _, ev, _, _ = run(frames)
    assert ev[0].level == "unresolved" and not ev[0].boundary


def test_replay_scores_only_a_displayed_frame():
    from eval.replay import verdict
    cue = {"valid_ms": [18000, 20900], "answerable": True}
    assert verdict(cue, "f015000") == "wrong"
    assert verdict(cue, "f020500") == "hit"
    assert verdict(cue, None) == "abstained"
    assert verdict({**cue, "answerable": False}, "f020500") == "wrong"


@pytest.mark.parametrize("text", [
    "दूध मत डालना", "अभी दूध नहीं डालना", "दूध ना डालें", "दूध न डालें",
    "दूध डालना मत", "जब गाजर ऐसी हो जाए तब दूध नहीं डालना", "थोड़ा सा भी दूध मत डालना",
    "doodh mat daalna", "do not add milk", "don't add milk", "जब तक गाजर गहरी न हो जाए तब तक दूध मत डालना",
])
def test_prohibition_cannot_become_an_instruction_even_when_video_shows_a_pour(text):
    steps, evidence, ingredients, questions = run(hero_frames(), text=text)
    assert len(steps) == 1 and steps[0].status == "needs_confirmation"
    assert "Add" not in steps[0].action
    assert steps[0].clips.hear_ms and not steps[0].clips.see_ms
    assert not ingredients and evidence[0].speech.quote == text
    assert not evidence[0].visual and not evidence[0].boundary
    assert questions[0].kind == "cue" and not questions[0].review_frames


def test_negation_in_alternate_reading_suspends_action_and_translation():
    words, u = say("दूध डालना", 21000)
    u.alternatives = ["अभी दूध नहीं डालना"]
    steps, ev, _, _ = transitions.run([u], words, hero_frames(), 60000, meanings={u.id: "Add milk"})
    assert steps[0].status == "needs_confirmation"
    assert ev[0].speech.meaning is None and ev[0].level == "unresolved"


def test_prohibition_cannot_supply_an_anchor_for_previous_utterance():
    wa, a = say("गाजर ऐसी हो जाए", 19000)
    wb, b = say("अब दूध मत डालना", 21000, uid="u001", offset=len(wa))
    _, evidence, _, _ = transitions.run([a, b], wa + wb, hero_frames(), 60000)
    assert len(evidence) == 2 and all(not e.boundary for e in evidence)


def test_quantity_does_not_clear_an_unrelated_conflict():
    steps, ev, ingredients, qs = run(hero_frames(), text="थोड़ा सा घी डालना")
    q = next(q for q in qs if q.kind == "quantity")
    answer = {"value": "1 spoon", "at": "now", "status": "family_corrected"}
    compose2.apply_answers(ev, steps, ingredients, qs, {q.id: answer})
    assert steps[0].status == "conflict" and ev[0].confirmation.status == "none"
    assert ev[0].quantity.text == "1 spoon" and ingredients[0].quantity.text == "1 spoon"


def test_ambiguous_observations_cannot_corroborate_a_single_clear_pour():
    frames = hero_frames()
    for f in frames:
        if f.ms > 21000:
            f.ambiguity = "might be water"
    assert run(frames)[1][0].level == "suggested"


@pytest.mark.parametrize("text, negated", [
    ("तो ये जो बेबी कॉर्न है ना इसको मैं काट रहा हूँ", False),
    ("मैंने एड किया ना इसकी कोटिंग देखो", False),
    ("दूध ना डालें", True),
    ("दूध न डालें", True),
])
def test_tag_particle_na_is_not_a_prohibition(text, negated):
    from api.instructions import _needs_wording_check
    _, u = say(text, 1000)
    assert _needs_wording_check(u) is negated
