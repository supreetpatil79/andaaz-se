from api import align, compose, vision
from tests.test_align import DUR, HERO, frame, hero_frames, pan, pour, say


def run(words, u, frames, calibration=None):
    matches, evs = align.ground([u], words, frames, DUR)
    return compose.compose([u], words, frames, matches, evs, DUR, [], calibration)


def test_hero_evidence_record_keeps_both_times():
    words, u = say(HERO, 24_000)
    steps, evidence, _, questions = run(words, u, hero_frames())
    [s], [ev] = steps, evidence
    assert s.status == "linked"
    assert ev.speech.interval_ms[0] == 24_000
    assert ev.visual.interval_ms[1] < 21_000
    assert ev.offset_ms < 0  # shown before it was said
    assert s.clips.see_ms[1] < 21_000 and s.clips.hear_ms[0] < 24_000 < s.clips.hear_ms[1]
    assert not [q for q in questions if q.kind != "quantity"]


def test_hidden_pan_produces_a_question_and_no_see_clip():
    frames = pan(12_000, 21_000, "unknown", vis=0.1, occluded=True) + pour(21_000, 25_000)
    words, u = say(HERO, 24_000)
    steps, _, _, questions = run(words, u, frames)
    assert steps[0].status == "needs_confirmation" and steps[0].clips.see_ms is None
    assert questions and questions[0].kind == "cue"


def test_vague_amount_stays_unknown_and_asks_the_family():
    words, u = say("थोड़ा सा घी डालो", 5_000)
    steps, evidence, ingredients, questions = run(words, u, [])
    assert evidence[0].quantity.source == "unknown" and evidence[0].quantity.grams is None
    assert questions[0].kind == "quantity"
    assert ingredients[0].name == "ghee" and ingredients[0].quantity.source == "unknown"


def test_uncalibrated_utensil_never_becomes_grams():
    q = compose.spoken_quantity("दो कटोरी दूध डालो", "milk", {})
    assert q.source == "spoken" and q.value == 2 and q.unit == "katori" and q.grams is None


def test_calibrated_utensil_converts_deterministically_with_source():
    q = compose.spoken_quantity("दो कटोरी दूध डालो", "milk", {"katori": 150})
    assert q.grams == round(2 * 150 * 1.03) and "family-calibrated" in q.derivation and "USDA" in q.derivation


def test_spoken_litre_of_milk():
    q = compose.spoken_quantity("एक लीटर दूध", "milk", {})
    assert q.grams == 1030


def test_misheard_ingredient_is_a_conflict_not_an_overwrite():
    # Noisy audio turned गाजर into राजमा; vision independently sees carrots.
    frames = pan(14_000, 21_000, "darker, glossy", ingredients=("grated carrots",)) + pour(21_000, 24_000)
    words, u = say("जब राजमा ऐसी हो जाए तब दूध डालना", 23_000)
    steps, evidence, _, questions = run(words, u, frames)
    assert steps[0].status == "conflict"
    assert evidence[0].conflicts[0].speech == "kidney beans" and "carrot" in evidence[0].conflicts[0].vision
    assert evidence[0].speech.quote.split()[1] == "राजमा"  # original words kept
    assert questions[0].kind == "conflict"


def test_family_answer_updates_quantity_and_keeps_original():
    words, u = say("थोड़ा सा घी डालो", 5_000)
    steps, evidence, ingredients, questions = run(words, u, [])
    q = next(q for q in questions if q.kind == "quantity")
    compose.apply_answers(evidence, steps, ingredients, questions, {
        q.id: {"status": "family_corrected", "value": "2 chammach", "at": "2026-12-18T10:00:00Z"}})
    assert evidence[0].quantity.source == "family" and ingredients[0].quantity.text == "2 chammach"
    assert evidence[0].speech.quote == "थोड़ा सा घी डालो"


def test_every_unsettled_step_and_unknown_amount_gets_a_question():
    words, u = say(HERO, 24_000)
    steps, evidence, ingredients, questions = run(words, u, hero_frames())
    assert steps[0].status == "linked"
    asked = {q.subject for q in questions if q.kind == "quantity"}
    assert asked == {"carrot", "milk"}  # nothing was said about amounts


def test_ingredient_answers_do_not_overwrite_each_other():
    words, u = say(HERO, 24_000)
    steps, evidence, ingredients, questions = run(words, u, hero_frames())
    qs = {q.subject: q for q in questions if q.kind == "quantity"}
    compose.apply_answers(evidence, steps, ingredients, questions, {
        qs["milk"].id: {"status": "family_corrected", "value": "1 litre", "at": "t"},
        qs["carrot"].id: {"status": "family_corrected", "value": "1 kilo", "at": "t"}})
    got = {g.name: g.quantity.text for g in ingredients}
    assert got == {"milk": "1 litre", "carrot": "1 kilo"}


def test_cue_question_without_a_frame_does_not_point_at_one():
    frames = pan(12_000, 21_000, "unknown", vis=0.1, occluded=True) + pour(21_000, 25_000)
    words, u = say(HERO, 24_000)
    _, _, _, questions = run(words, u, frames)
    cue = next(q for q in questions if q.kind == "cue")
    assert cue.frame_id is None and "couldn't see" in cue.text_en


def test_vision_parser_drops_invented_ids_and_clamps_visibility():
    text = '{"frames":[{"id":"f001000","ingredients":["carrots"],"action":"none","state":"x","visibility":3,"occluded":false},' \
           '{"id":"f999999","ingredients":[],"action":"none","state":"x","visibility":0.5,"occluded":false}]}'
    obs = vision._parse(text, ["f001000"])
    assert [o.id for o in obs] == ["f001000"] and obs[0].visibility == 1.0 and obs[0].ms == 1000


def test_sampling_is_denser_around_spoken_references():
    words, u = say(HERO, 20_000)
    t = vision.sample_times(30_000, words, [u], [])
    near = [x for x in t if 19_000 <= x <= 23_000]
    far = [x for x in t if 2_000 <= x <= 6_000]
    assert len(near) > 2 * len(far)


def test_each_ingredient_gets_the_amount_said_before_it():
    q = compose.spoken_quantities("यहाँ पर आधा चम्मच काली मिर्च पाउडर, हाफ टीस्पून लाल मिर्च पाउडर डाल रही हूँ", {})
    assert q["black pepper"].text == "आधा चम्मच" and q["black pepper"].grams is None
    assert q["chilli powder"].value == 0.5 and q["chilli powder"].unit == "teaspoon"


def test_tablespoons_are_volume_without_invented_grams():
    q = compose.spoken_quantities("तो मैं यहाँ पे 3 टेबलस्पून कॉर्नफ्लोर और 2 टेबलस्पून मैदा ऐड कर रही हूँ", {})
    assert (q["cornflour"].value, q["maida"].value) == (3, 2)
    assert q["maida"].grams is None and "no cited density" in q["maida"].derivation


def test_vague_amount_before_one_ingredient_does_not_leak_to_another():
    q = compose.spoken_quantities("थोड़ा सा नमक और 2 टेबलस्पून मैदा", {})
    assert q["salt"].source == "unknown" and q["maida"].source == "spoken"


def test_negated_instruction_is_not_a_step():
    words, u = say("पानी वगैरह हमें यहाँ पे कुछ भी एड नहीं करना है", 5_000)
    steps, _, _, _ = run(words, u, [])
    assert steps == []


def test_flour_seen_is_compatible_with_maida_said():
    from api import lexicon
    assert lexicon.vision_ingredient("white flour") == "flour" and lexicon.compatible("flour", "maida")
    assert lexicon.compatible("salt", "maida") and not lexicon.compatible("salt", "carrot")  # white powders look alike
    assert [n for _, n in lexicon.find_ingredients("आधा चम्मच काली मिर्च पाउडर".split())] == ["black pepper"]


def test_negation_elsewhere_in_the_sentence_keeps_the_instruction():
    words, u = say("तो मैं यहाँ पे 3 टेबलस्पून कॉर्नफ्लोर ऐड कर रही हूँ अगर कोटिंग नहीं आ रही है", 5_000)
    steps, _, ingredients, _ = run(words, u, [])
    assert len(steps) == 1
    assert next(g for g in ingredients if g.name == "cornflour").quantity.value == 3
