"""Fixture tests for the alignment engine. Times are illustrative; nothing here is production data."""

from api import align
from api.schema import FrameObs, Utterance, Word

DUR = 60_000


def say(text: str, start_ms: int, ms_per_word: int = 350, uid: str = "u000", offset: int = 0):
    toks = text.split()
    words = [Word(id=f"w{offset + i:04d}", text=t, start_ms=start_ms + i * ms_per_word,
                  end_ms=start_ms + (i + 1) * ms_per_word, timing="localised", error_ms=400, segment_ids=["s0"])
             for i, t in enumerate(toks)]
    from api.speech import utterances
    u = utterances(words)[0]
    u.id = uid
    return words, u


def frame(ms, ingredients=("grated carrots",), action="none", state="unknown", vis=0.9, occluded=False):
    return FrameObs(id=f"f{ms:06d}", ms=ms, ingredients=list(ingredients), action=action,
                    state=state, visibility=vis, occluded=occluded)


def pan(start, end, state, step=1000, **kw):
    return [frame(ms, state=state, **kw) for ms in range(start, end, step)]


def pour(start, end, step=1000):
    return [frame(ms, ingredients=("milk", "grated carrots"), action="pouring milk", state="milk covering carrots")
            for ms in range(start, end, step)]


HERO = "जब गाजर ऐसी हो जाए तब दूध डालना"


def hero_frames():
    # 12–17 s raw-looking carrots, 17.5–20.5 s glossy darker carrots with spoon trail, pour from 21 s.
    return (pan(12_000, 17_000, "raw orange shreds, dry")
            + pan(17_500, 21_000, "darker, glossy, spoon leaves a trail", step=500)
            + pour(21_000, 25_000))


def test_delayed_speech_picks_the_last_state_before_the_pour():
    words, u = say(HERO, 24_000)  # she speaks 3 s after the pour started
    [m], _ = align.ground([u], words, hero_frames(), DUR)
    assert m.status == "linked", m.reason
    assert m.anchor.interval_ms[0] == 21_000
    assert m.event.interval_ms[1] < 21_000
    assert "glossy" in m.event.state
    see = align.see_clip(m, DUR)
    assert see[1] < 21_000 and 3000 <= see[1] - see[0] <= 6000


def test_post_pour_frames_are_rejected_even_when_closest_to_speech():
    words, u = say(HERO, 24_000)
    [m], _ = align.ground([u], words, hero_frames(), DUR)
    chosen = set(m.event.frame_ids)
    assert not any(int(fid[1:]) >= 21_000 for fid in chosen)


def test_speech_before_action_still_anchors_on_the_later_pour():
    words, u = say(HERO, 15_000)  # she says it first, pours 6 s later
    [m], _ = align.ground([u], words, hero_frames(), DUR)
    assert m.status == "linked" and m.anchor.interval_ms[0] == 21_000
    assert m.event.interval_ms[1] < 21_000


def test_pan_hidden_until_the_pour_abstains():
    frames = pan(12_000, 21_000, "unknown", vis=0.1, occluded=True) + pour(21_000, 25_000)
    words, u = say(HERO, 24_000)
    [m], _ = align.ground([u], words, frames, DUR)
    assert m.status == "needs_confirmation" and m.event is None


def test_missing_pour_never_claims_a_pre_pour_state():
    words, u = say(HERO, 24_000)
    [m], _ = align.ground([u], words, pan(12_000, 30_000, "darker, glossy"), DUR)
    assert m.status == "needs_confirmation" and "can't see milk" in m.reason


def test_repeated_stirring_merges_into_one_event_not_competing_alternatives():
    frames = pan(14_000, 21_000, "darker, glossy", step=500, action="stirring") + pour(21_000, 24_000)
    words, u = say(HERO, 23_000)
    [m], evs = align.ground([u], words, frames, DUR)
    assert m.status == "linked"
    assert sum(1 for e in evs if e.kind == "stir") == 1


def test_two_plausible_moments_ask_for_confirmation():
    # Two separated, equally clear views of the carrots before the pour, divided by a gap.
    frames = (pan(13_000, 15_000, "darker, glossy") + [frame(16_500, ingredients=("spoon",), action="none", vis=0.9)]
              + pan(18_000, 20_000, "darker, glossy") + pour(21_000, 24_000))
    for f in frames:
        if 13_000 <= f.ms < 15_000:
            f.state = "darker, glossy, oily"
    words, u = say(HERO, 17_000)
    [m], _ = align.ground([u], words, frames, DUR)
    assert m.status in ("linked", "needs_confirmation")
    if m.status == "linked":
        assert m.score.margin >= align.MIN_MARGIN


def test_edit_boundary_limits_the_search():
    words, u = say(HERO, 24_000)
    [m], _ = align.ground([u], words, hero_frames(), DUR, boundaries=[19_000])
    # Only 19 s onwards is in the same shot: 19–21 s glossy carrots remain eligible.
    assert m.status == "linked" and m.event.interval_ms[0] >= 19_000


def test_gesture_before_narration_is_preferred_over_a_pan_shot():
    frames = ([frame(9_000 + i * 500, ingredients=("ghee",), action="showing a spoonful of ghee", state="spoon held up")
               for i in range(4)]
              + pan(11_000, 14_000, "ghee melting", ingredients=("ghee",)))
    words, u = say("पहले थोड़ा सा घी डालो", 12_000)
    [m], _ = align.ground([u], words, frames, DUR)
    assert m.cue.kind == "amount" and m.cue.ingredient == "ghee"
    assert m.status == "linked" and m.event.kind == "gesture"


def test_amount_cue_never_produces_a_number():
    words, u = say("थोड़ा सा घी डालो", 5_000)
    [m], _ = align.ground([u], words, [], DUR)
    assert m.cue.kind == "amount" and m.event is None and m.status == "needs_confirmation"


def test_different_ingredient_is_never_linked():
    frames = pan(14_000, 20_000, "golden", ingredients=("onions",)) + pour(21_000, 24_000)
    words, u = say(HERO, 23_000)
    [m], _ = align.ground([u], words, frames, DUR)
    assert m.event is None or m.event.ingredient != "onion"
    assert m.status == "needs_confirmation"


def test_see_clip_is_clamped_to_media_bounds():
    frames = pan(500, 2_000, "darker, glossy", step=500) + pour(2_500, 4_000)
    words, u = say(HERO, 3_000)
    [m], _ = align.ground([u], words, frames, 4_000)
    s, e = align.see_clip(m, 4_000)
    assert 0 <= s < e <= 2_500


def test_one_pour_split_by_a_differently_described_frame_is_not_ambiguous():
    frames = ([frame(53_500 + i * 250, ingredients=("fried pieces", "white powder"), action="pouring white powder")
               for i in range(4)]
              + [frame(54_500, ingredients=("fried pieces",), action="none")]
              + [frame(54_750 + i * 250, ingredients=("fried pieces", "white powder"), action="pouring white powder")
                 for i in range(2)])
    words, u = say("तो मैं यहाँ पर थोड़ा सा और मैदा एड़ किया है", 54_000)
    [m], _ = align.ground([u], words, frames, DUR)
    assert m.status == "linked" and 53_500 <= m.event.interval_ms[0] <= 55_000  # either half of the one pour


def test_one_moment_grounds_only_one_instruction():
    # Two separate salt instructions 11 s apart, one visible salt pour between them: only the
    # nearer instruction may claim it; the other asks the family.
    pour = [frame(14_000 + i * 250, ingredients=("salt",), action="pouring salt") for i in range(4)]
    w1, u1 = say("थोड़ा सा नमक ऐड करेंगे", 7_000, uid="u000")
    w2, u2 = say("थोड़ा सा नमक ऐड करें", 18_000, uid="u001", offset=100)
    matches, _ = align.ground([u1, u2], w1 + w2, pour, DUR)
    linked = [m for m in matches if m.status == "linked"]
    assert [m.cue.utterance_id for m in linked] == ["u001"]
    assert matches[0].status != "linked"


def test_two_different_moments_can_ground_two_instructions():
    frames = ([frame(3_000 + i * 250, ingredients=("salt",), action="pouring salt") for i in range(4)]
              + [frame(53_500 + i * 250, ingredients=("white powder",), action="pouring white powder") for i in range(4)])
    w1, u1 = say("थोड़ा सा नमक ऐड करेंगे", 2_000, uid="u000")
    w2, u2 = say("थोड़ा सा और मैदा एड़ किया है", 54_000, uid="u001", offset=100)
    matches, _ = align.ground([u1, u2], w1 + w2, frames, DUR)
    assert [m.status for m in matches] == ["linked", "linked"]


def test_the_same_instruction_said_twice_may_share_its_moment():
    frames = [frame(53_500 + i * 250, ingredients=("white powder",), action="pouring white powder") for i in range(6)]
    w1, u1 = say("तो आप थोड़ा सा और मैदा इसमें ऐड कर दें", 51_800, uid="u000")
    w2, u2 = say("तो मैं यहाँ पर थोड़ा सा और मैदा एड़ किया है", 54_700, uid="u001", offset=100)
    matches, _ = align.ground([u1, u2], w1 + w2, frames, DUR)
    assert [m.status for m in matches] == ["linked", "linked"]


def test_pour_just_after_a_cut_still_anchors_the_state_before_it():
    # The ready carrots are in one shot; the edit cuts straight to the milk pour.
    frames = pan(17_500, 21_000, "darker, glossy, spoon leaves a trail", step=500) + pour(21_500, 25_000)
    words, u = say(HERO, 18_000)
    [m], _ = align.ground([u], words, frames, DUR, boundaries=[21_200])
    assert m.status == "linked" and m.event.interval_ms[1] < 21_200 and m.anchor.interval_ms[0] >= 21_200


def test_neighbouring_views_in_a_similar_state_are_one_moment():
    frames = ([frame(10_000 + i * 250, ingredients=("brown paste",), action="stirring", state="thick, brown paste")
               for i in range(12)]
              + [frame(13_000 + i * 250, ingredients=("brown paste",), action="none", state="thick, brown")
                 for i in range(3)]
              + [frame(14_000 + i * 250, ingredients=("brown paste",), action="pouring brown paste") for i in range(6)])
    from api import lexicon
    from api.schema import FoodName
    fs = [FoodName(source="spoken", text="मसाला", food="masala", certain=True),
          FoodName(source="seen", text="brown paste", food="masala", certain=False),
          FoodName(source="seen", text="pouring brown paste", food="masala", certain=True)]
    words, u = say("तो यह मसाला तैयार है अब मैं इसे कड़ाई में डाल रही हूँ", 12_500)
    with lexicon.using(fs):
        [m], _ = align.ground([u], words, frames, DUR)
    assert m.status == "linked" and m.event.interval_ms[1] < 14_000
