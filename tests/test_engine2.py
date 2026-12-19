"""Engine v2 regression tests: one per failure category named in the v2 brief, plus level rules.

Every scene is constructed (no real footage) and recipe-neutral: the words and foods vary, the
behaviour under test does not.
"""

from api import compose2, engine2, instructions, lexicon, lexicon2
from api.schema import FrameObs, Verification

from .test_align import say


def fr(ms, action="none", ingredients=(), obj=None, state="unknown", vis=0.9, shot=0, modifier=None, container=None):
    return FrameObs(id=f"f{ms:06d}", ms=ms, ingredients=list(ingredients), action=action, object=obj, state=state,
                    visibility=vis, shot=shot, action_modifier=modifier, container=container)


def run(texts, frames, verifier=None, gap=800):
    words, utts, t = [], [], 0
    for k, text in enumerate(texts):
        if isinstance(text, tuple):
            t, text = text
        w, u = say(text, t, uid=f"u{k:03d}", offset=k * 100)
        words += w
        utts.append(u)
        t = u.end_ms + gap
    dur = max([f.ms for f in frames] + [utts[-1].end_ms]) + 2000
    steps, ev, ing, qs = engine2.run(utts, words, frames, dur, verifier=verifier)
    return steps, ev, ing, qs


def by_level(ev):
    return [e.level for e in ev]


# 1. Unknown ingredient: an action demonstration still counts when the food has no name.
def test_unknown_food_cutting_is_linked_by_action():
    frames = [fr(ms, "none", obj="pale yellow cylinders on a board") for ms in range(0, 4000, 1000)]
    frames += [fr(ms, "cutting", obj="pale yellow cylinders", modifier="diagonally") for ms in range(4000, 9000, 1000)]
    frames += [fr(ms, "none", obj="cut pieces in a bowl") for ms in range(9000, 14000, 1000)]
    steps, ev, _, _ = run([(3500, "ये बेबी कॉर्न को डायगनली कट करें")], frames)
    assert ev[0].level == "verified"
    assert 4000 <= ev[0].visual.interval_ms[0] <= 8000
    assert "diagonally" in steps[0].action


def test_unknown_food_does_not_verify_an_ingredient_claim():
    # "this much X": the identity is the claim, so an unnamed powder can be suggested, not verified
    frames = [fr(ms, "none", obj="steel pan") for ms in range(0, 3000, 1000)]
    frames += [fr(ms, "adding", obj="a spoon of white powder") for ms in range(3000, 6000, 1000)]
    _, ev, _, _ = run([(2500, "इतना नमक डालें")], frames)
    assert ev[0].claim == "ingredient"
    assert ev[0].level != "verified"


# 2. Delayed narration: the action happens ~8-10 s after the words.
def test_narration_leading_the_action_by_nine_seconds():
    frames = [fr(ms, "none", ingredients=("onion",)) for ms in range(0, 11000, 1000)]
    frames += [fr(ms, "chopping", ingredients=("onion",)) for ms in range(11000, 15000, 1000)]
    _, ev, _, _ = run([(1500, "अब प्याज़ को बारीक काटेंगे")], frames)
    assert ev[0].level in ("verified", "suggested")
    assert ev[0].candidates[0].interval_ms[0] >= 11000 if ev[0].level == "suggested" else ev[0].visual.interval_ms[0] >= 11000


def test_narration_after_the_action_is_found():
    frames = [fr(ms, "stirring", ingredients=("rice",), container="pot") for ms in range(0, 4000, 1000)]
    frames += [fr(ms, "none", ingredients=("rice",)) for ms in range(4000, 12000, 1000)]
    _, ev, _, _ = run([(6000, "चावल को अच्छे से मिक्स किया")], frames)
    top = ev[0].visual.interval_ms if ev[0].visual else ev[0].candidates[0].interval_ms
    assert top[0] < 4000


# 3. Dropped pointer word: no "aise"/"ye", the instruction is still extracted and grounded.
def test_dropped_pointer_word_still_gives_an_instruction():
    frames = [fr(ms, "none", ingredients=("carrot",)) for ms in range(0, 3000, 1000)]
    frames += [fr(ms, "grating", ingredients=("carrot",)) for ms in range(3000, 7000, 1000)]
    with lexicon.using(lexicon2.base_names()):
        w, u = say("गाजर को कद्दूकस करें", 2000)
        ins = instructions.extract([u], w)
    assert len(ins) == 1 and ins[0].action == "grate" and ins[0].pointer is None
    _, ev, _, _ = run([(2000, "गाजर को कद्दूकस करें")], frames)
    assert ev[0].level == "verified"


def test_alternative_reading_supplies_a_dropped_pointer_but_keeps_the_original():
    from api.schema import Utterance
    w, u = say("प्याज़ को डायगनल में काटें", 1000)
    u2 = Utterance(**{**u.model_dump(), "alternatives": ["इसे ऐसे डायगनली कट करें"]})
    with lexicon.using(lexicon2.base_names()):
        ins = instructions.extract([u2], w)
    assert ins[0].pointer == "state" and ins[0].reading == "alternative"
    assert u2.text == u.text  # original transcript untouched


# 4. Cross-shot action: the action continues after a camera cut.
def test_action_continues_into_the_next_shot():
    frames = [fr(ms, "none", obj="green leaves", shot=0) for ms in range(0, 5000, 1000)]
    frames += [fr(ms, "sprinkling green leaves", ingredients=("coriander",), shot=1) for ms in range(5000, 9000, 1000)]
    _, ev, _, _ = run([(3000, "ऊपर से धनिया से गार्निश करें")], frames)
    top = ev[0].visual or ev[0].candidates[0]
    assert top.interval_ms[0] >= 5000


def test_far_shot_with_only_the_same_food_is_not_matched():
    frames = [fr(ms, "none", obj="empty counter", shot=0) for ms in range(0, 6000, 1000)]
    frames += [fr(ms, "none", ingredients=("paneer",), shot=3) for ms in range(15000, 19000, 1000)]
    _, ev, _, _ = run([(2000, "पनीर ऐसे काटना है")], frames)
    assert ev[0].level != "verified"


# 5. Compound nouns: the head is the thing, the modifier is not.
def test_compound_noun_head_is_resolved():
    with lexicon.using(lexicon2.base_names()):
        assert [e.name for e in lexicon2.entities("यह चिली वाली ग्रेवी तैयार है".split())] == ["gravy"]
        assert [e.name for e in lexicon2.entities("यह सॉस का जो मिक्सचर है".split())] == ["sauce"]
        assert [e.name for e in lexicon2.entities("चिली सॉस और सोया सॉस".split())] == ["chilli sauce", "soy sauce"]


def test_compound_noun_state_is_not_contradicted_by_its_modifier():
    frames = [fr(ms, "stirring", obj="thick red gravy", ingredients=("gravy",), state="thick, glossy, red") for ms in range(0, 6000, 1000)]
    frames += [fr(ms, "adding fried pieces", ingredients=("fried baby corn",)) for ms in range(6000, 9000, 1000)]
    _, ev, _, _ = run([(2000, "यह चिली वाली ग्रेवी तैयार है"), (3500, "अब इसमें बेबी कॉर्न ऐड करेंगे")], frames)
    assert not any(c.kind == "ingredient" for c in ev[0].conflicts)
    assert ev[0].level in ("verified", "suggested")
    top = ev[0].visual or ev[0].candidates[0]
    assert top.interval_ms[1] < 6000  # the state before the addition, not the addition


# 6. Already-present foods are not contradictions; unmentioned additions are omissions.
def test_present_unmentioned_food_is_not_a_contradiction():
    frames = [fr(ms, "stirring", ingredients=("capsicum", "onion")) for ms in range(0, 8000, 1000)]
    _, ev, _, _ = run([(2000, "प्याज़ को ऐसे भूनना है")], frames)
    assert ev[0].conflicts == []


def test_unmentioned_addition_is_an_omission_question_not_a_conflict():
    frames = [fr(ms, "stirring", ingredients=("onion",)) for ms in range(0, 4000, 1000)]
    frames += [fr(ms, "adding cumin seeds", ingredients=("onion",)) for ms in range(4000, 7000, 1000)]
    steps, ev, _, qs = run([(1000, "प्याज़ को भूनें")], frames)
    assert [c.kind for e in ev for c in e.conflicts] == ["omission"]
    assert any(q.kind == "omission" and q.subject == "cumin" for q in qs)
    assert all(s.status != "conflict" for s in steps)


def test_affirmative_incompatible_addition_is_a_contradiction():
    frames = [fr(ms, "none", ingredients=("pan",)) for ms in range(0, 2000, 1000)]
    frames += [fr(ms, "pouring milk", ingredients=("milk",)) for ms in range(2000, 6000, 1000)]
    steps, ev, _, _ = run([(1500, "थोड़ा पानी डालें")], frames)
    assert [c.kind for c in ev[0].conflicts] == ["ingredient"]
    assert steps[0].status == "conflict"


# Levels and verification
def test_two_equal_moments_are_suggested_not_verified():
    frames = [fr(ms, "stirring", ingredients=("dal",)) for ms in range(0, 3000, 1000)]
    frames += [fr(ms, "none", obj="lid") for ms in range(3000, 6000, 1000)]
    frames += [fr(ms, "stirring", ingredients=("dal",)) for ms in range(6000, 9000, 1000)]
    _, ev, _, qs = run([(4000, "दाल को चलाते रहें")], frames)
    assert ev[0].level == "suggested"
    assert 2 <= len(ev[0].candidates) <= 3
    assert any(q.kind == "choose" and len(q.options) == len(ev[0].candidates) for q in qs)


def test_suggested_candidates_are_not_visual_links():
    frames = [fr(ms, "stirring", ingredients=("dal",)) for ms in range(0, 3000, 1000)]
    frames += [fr(ms, "none", obj="lid") for ms in range(3000, 6000, 1000)]
    frames += [fr(ms, "stirring", ingredients=("dal",)) for ms in range(6000, 9000, 1000)]
    steps, ev, _, _ = run([(4000, "दाल को चलाते रहें")], frames)
    assert ev[0].visual is None and steps[0].status == "suggested"


def test_verifier_choice_needs_real_frame_ids_and_records_before_level():
    frames = [fr(ms, "stirring", ingredients=("dal",)) for ms in range(0, 3000, 1000)]
    frames += [fr(ms, "none", obj="lid") for ms in range(3000, 6000, 1000)]
    frames += [fr(ms, "stirring", ingredients=("dal",)) for ms in range(6000, 9000, 1000)]
    calls = []

    def good(ev, text, intervals):
        calls.append(intervals)
        k = next(i for i, iv in enumerate(intervals) if iv[0] >= 6000)
        return Verification(model="test", choice=k, frame_ids=["v007000"], reason="spoon moving in the dal")

    _, ev, _, qs = run([(4000, "दाल को चलाते रहें")], frames, verifier=good)
    assert len(calls) == 1
    assert ev[0].level_before_verify == "suggested" and ev[0].level == "verified"
    assert ev[0].visual.interval_ms[0] >= 6000
    assert not any(q.kind == "choose" for q in qs)

    def none(ev, text, intervals):
        return Verification(model="test", choice=None, reason="none of them")

    _, ev, _, qs = run([(4000, "दाल को चलाते रहें")], frames, verifier=none)
    assert ev[0].level == "unresolved" and ev[0].visual is None
    assert any(q.kind == "cue" for q in qs)


def test_verify_rejects_a_choice_without_cited_frames(tmp_path):
    from api import verify
    p = tmp_path / "a.jpg"
    p.write_bytes(b"\xff\xd8\xff")
    cands = [[("v001000", p)], [("v005000", p)]]
    got = verify.verify("Mix", "मिक्स करें", cands, lambda s, c, parts: '{"choice": 2, "frame_ids": ["v001000"], "reason": "x"}')
    assert got.choice is None
    got = verify.verify("Mix", "मिक्स करें", cands, lambda s, c, parts: '{"choice": 2, "frame_ids": ["v005000"], "reason": "x"}')
    assert got.choice == 1 and got.frame_ids == ["v005000"]
    got = verify.verify("Mix", "मिक्स करें", cands, lambda s, c, parts: "I think the second one")
    assert got.choice is None


def test_missing_evidence_is_not_negative():
    # Same scene with and without a state reading: the missing state must not lower support.
    base = [fr(ms, "none") for ms in range(0, 2000, 1000)] + \
           [fr(ms, "boiling", ingredients=("rice",), container="pot") for ms in range(2000, 6000, 1000)]
    _, a, _, _ = run([(1500, "चावल को उबालें")], base)
    assert a[0].level == "verified"
    ch = {c.name: c for c in a[0].candidates[0].channels}
    assert ch["state"].value is None and ch["state"].penalty == 0
    assert ch["ingredient"].value is not None


def test_event_status_classes():
    from api.ground2 import events
    evs = events([fr(0, "adding milk", ("milk",)), fr(3000, "draining", ("pasta",)), fr(6000, "chopping", ("onion",)),
                  fr(9000, "none", ("rice",)), fr(12000, "unknown", ("rice",))])
    assert [compose2.event_status(e) for e in evs] == ["being_added", "being_removed", "being_transformed", "present", "unknown"]


def test_food_in_the_pan_is_not_what_is_being_added():
    # "add salt" while a spoon of white powder goes into a pan of potatoes: no contradiction, and the
    # addition stays a candidate
    frames = [fr(ms, "none", ingredients=("potato",)) for ms in range(0, 3000, 1000)]
    frames += [fr(ms, "adding white powder from a spoon", ingredients=("potato",)) for ms in range(3000, 6000, 1000)]
    _, ev, _, _ = run([(2500, "थोड़ा सा नमक डालें")], frames)
    assert ev[0].conflicts == []
    top = ev[0].visual or ev[0].candidates[0]
    assert 3000 <= top.interval_ms[0] <= 5000


def test_a_single_frame_misreading_is_not_a_contradiction():
    frames = [fr(0, "none"), fr(1000, "pouring milk"), fr(1500, "pouring white liquid"), fr(2000, "pouring white liquid")]
    _, ev, _, _ = run([(500, "थोड़ा पानी डालें")], frames)
    assert ev[0].conflicts == []


def test_conditional_clause_without_action_is_not_a_step():
    with lexicon.using(lexicon2.base_names()):
        w, u = say("अगर आपको लगता है कि फ्लोर कम है, अच्छे से कोटिंग नहीं आ रही है,", 0)
        assert instructions.extract([u], w) == []


def test_verifier_cannot_promote_an_ingredient_claim_without_food_evidence():
    frames = [fr(ms, "adding something from a spoon") for ms in range(0, 2000, 1000)]
    frames += [fr(ms, "none", obj="lid") for ms in range(2000, 5000, 1000)]
    frames += [fr(ms, "adding something from a spoon") for ms in range(5000, 7000, 1000)]

    def pick(ev, text, intervals):
        return Verification(model="test", choice=0, frame_ids=["v000500"], reason="spoon tipping")

    _, ev, _, _ = run([(3000, "इतना नमक डालें")], frames, verifier=pick)
    assert ev[0].level != "verified"


def test_recipe_introduction_is_not_a_step_in_2_2():
    text = "आज मैं आपसे शेयर करने वाली हूँ क्रिस्पी चिली बेबी कॉर्न की रेसिपी"
    with lexicon.using(lexicon2.base_names()):
        w, u = say(text, 0)
        assert instructions.extract([u], w, skip_intro=True) == []
        w2, u2 = say("अब इसमें मैदा डालें, यह इस रेसिपी का राज़ है", 0)
        assert len(instructions.extract([u2], w2, skip_intro=True)) == 1  # an action keeps it a step
