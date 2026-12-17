"""Open-vocabulary food names, pointing with ye/yah, and contradictions on positive evidence.
Sentences are made up for the tests; none comes from the held-out clips."""

from api import align, compose, foods, lexicon
from api.schema import FoodName
from tests.test_align import DUR, frame, say


def names(*spoken, seen=()):
    return ([FoodName(source="spoken", text=t, food=f, certain=True) for t, f in spoken]
            + [FoodName(source="seen", text=t, food=f, certain=c) for t, f, c in seen])


def test_parse_keeps_only_forms_that_were_said_and_labels_that_were_given():
    words, u = say("अब इसमें हरा धनिया डालेंगे", 1_000)
    data = {"spoken": [{"form": "हरा धनिया", "food": "Coriander"}, {"form": "पुदीना", "food": "mint"}],
            "seen": [{"label": "green leaves", "food": "coriander", "certain": False},
                     {"label": "invented label", "food": "x", "certain": True}]}
    out = foods.parse(data, [u], ["green leaves"])
    assert [(f.source, f.text, f.food, f.certain) for f in out] == [
        ("spoken", "हरा धनिया", "coriander", True), ("seen", "green leaves", "coriander", False)]


def test_names_apply_only_inside_the_block():
    with lexicon.using(names(("सोया सॉस", "soy sauce"), seen=[("dark liquid", "soy sauce", False)])):
        assert [n for _, n in lexicon.find_ingredients("एक चम्मच सोया सॉस डालें".split())] == ["soy sauce"]
        assert lexicon.vision_ingredient("dark liquid") == "soy sauce"
        assert lexicon.certain_food("dark liquid") is None          # a reading, not a sighting
    assert lexicon.find_ingredients("सोया सॉस".split()) == []


def test_a_bare_kind_is_compatible_with_its_named_forms():
    assert lexicon.compatible("sauce", "soy sauce") and lexicon.compatible("tomato sauce", "sauce")
    assert not lexicon.compatible("soy sauce", "tomato sauce") and not lexicon.compatible("sauce", "tomato")


def test_ye_with_a_food_points_at_how_it_looks_now():
    frames = ([frame(ms, ingredients=("chopped ginger",), action="stirring") for ms in range(1_000, 9_000, 500)]
              + [frame(ms, ingredients=("green peppers",), action="stirring") for ms in range(20_000, 24_000, 500)])
    words, u = say("ये अदरक और लहसुन को हल्का भून लेंगे", 2_000)
    [m], _ = align.ground([u], words, frames, DUR)
    assert m.cue.kind == "state" and m.cue.ingredient == "ginger" and m.cue.also == ("garlic",)
    assert m.status == "linked" and m.event.interval_ms[0] < 9_000


def test_ye_without_a_food_is_not_a_cue():
    words, u = say("एक बार यह अच्छे से भुन जाए", 2_000)
    matches, _ = align.ground([u], words, [frame(2_000)], DUR)
    assert matches == []


def test_this_mixture_is_ready_now_pour_it_finds_the_view_before_the_pour():
    fs = names(("मसाला", "masala"), seen=[("brown paste", "masala", False), ("pouring brown paste", "masala", True)])
    frames = ([frame(ms, ingredients=("brown paste",), action="stirring", state="smooth brown paste")
               for ms in range(10_000, 14_000, 500)]
              + [frame(ms, ingredients=("brown paste",), action="pouring brown paste") for ms in range(15_000, 18_000, 500)])
    words, u = say("तो यह मसाला तैयार है अब मैं इसे कड़ाई में डाल रही हूँ", 13_000)
    with lexicon.using(fs):
        [m], _ = align.ground([u], words, frames, DUR)
    assert m.cue.kind == "state_before_action" and m.cue.action_ingredient == "masala"
    assert m.status == "linked" and m.event.interval_ms[1] < 15_000


def test_not_seeing_the_named_food_is_not_a_contradiction():
    # Water was named, only onions (named earlier) are in view: nothing contradicts her.
    w0, u0 = say("अब प्याज डाल रही हूँ", 1_000, uid="u000")
    w1, u1 = say("थोड़ा सा पानी डालें", 12_000, uid="u001", offset=100)
    frames = [frame(ms, ingredients=("onions",), action="stirring") for ms in range(8_000, 18_000, 500)]
    matches, evs = align.ground([u0, u1], w0 + w1, frames, DUR)
    _, evidence, _, _ = compose.compose([u0, u1], w0 + w1, frames, matches, evs, DUR, [])
    assert all(not e.conflicts for e in evidence)


def test_a_clearly_seen_food_she_never_named_is_a_contradiction():
    w, u = say("थोड़ा सा पानी डालें", 12_000)
    frames = [frame(ms, ingredients=("grated carrots",), action="stirring") for ms in range(8_000, 18_000, 500)]
    matches, evs = align.ground([u], w, frames, DUR)
    _, evidence, _, _ = compose.compose([u], w, frames, matches, evs, DUR, [])
    assert [(c.speech, c.vision) for c in evidence[0].conflicts] == [("water", "carrot")]


def test_model_variants_snap_to_known_names():
    assert [foods.snap(x) for x in ("red chilli powder", "onions", "gajar", "soy sauce")] == [
        "chilli powder", "onion", "carrot", "soy sauce"]


def test_a_food_she_names_later_is_not_a_surprise():
    w0, u0 = say("अब सारे सॉस ऐड कर लेंगे", 2_000, uid="u000")
    w1, u1 = say("साथ ही काली मिर्च ले रही हूँ", 30_000, uid="u001", offset=100)
    frames = [frame(ms, ingredients=("black pepper",), action="stirring") for ms in range(2_000, 8_000, 500)]
    with lexicon.using(names(("सॉस", "sauce"))):
        matches, evs = align.ground([u0, u1], w0 + w1, frames, DUR)
        _, evidence, _, _ = compose.compose([u0, u1], w0 + w1, frames, matches, evs, DUR, [])
    assert all(not e.conflicts for e in evidence)


def test_mixture_is_a_noun_not_the_verb_mix():
    assert lexicon.verb_of("मिक्सचर") is None and lexicon.verb_of("मिक्स") == "stir"
