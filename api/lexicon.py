"""Small, explicit vocabulary for Hindi/Hinglish kitchen speech and for vision labels.

Kept deliberately narrow: anything not listed stays unknown rather than guessed.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar

from .speech import norm

# Per-job open-vocabulary names (api/foods.py), layered over the fixed lists below.
_EXTRA: ContextVar[dict | None] = ContextVar("andaaz_foods", default=None)


@contextmanager
def using(foods) -> object:
    """Within this block, spoken forms and vision labels from `foods` are known foods."""
    forms: dict[str, str] = {}
    labels: dict[str, tuple[str, bool]] = {}
    for f in foods or []:
        if f.source == "spoken":
            forms[" ".join(norm(t) for t in f.text.split())] = f.food
            forms.setdefault(norm(f.food), f.food)
        else:
            labels[norm(f.text)] = (f.food, f.certain)
            if f.certain:
                forms.setdefault(norm(f.food), f.food)
    token = _EXTRA.set({"forms": forms, "labels": labels})
    try:
        yield
    finally:
        _EXTRA.reset(token)

INGREDIENTS: dict[str, set[str]] = {
    "carrot": {"गाजर", "gajar", "gaajar", "carrot", "carrots"},
    "milk": {"दूध", "doodh", "dudh", "milk"},
    "ghee": {"घी", "ghee", "ghi"},
    "sugar": {"चीनी", "शक्कर", "cheeni", "chini", "shakkar", "sugar"},
    "cardamom": {"इलायची", "elaichi", "ilaichi", "cardamom"},
    "nuts": {"मेवा", "मेवे", "काजू", "बादाम", "kaju", "badam", "mewa", "nuts", "almonds", "cashews"},
    "khoya": {"खोया", "मावा", "khoya", "mawa"},
    "water": {"पानी", "paani", "pani", "water"},
    "salt": {"नमक", "namak", "salt"},
    "black pepper": {"काली मिर्च", "पेपर", "kali mirch", "pepper", "black pepper"},
    "chilli powder": {"लाल मिर्च", "मिर्च", "mirch", "lal mirch", "chilli", "chili", "chilli powder", "chili powder"},
    "cornflour": {"कॉर्नफ्लोर", "कॉर्न फ्लोर", "cornflour", "cornstarch", "corn starch"},
    "maida": {"मैदा", "maida", "all-purpose flour", "refined flour"},
    "baby corn": {"बेबी कॉर्न", "बेबी कोन", "बेबीकॉर्न", "कॉर्न", "baby corn", "babycorn", "corn"},
    "oil": {"तेल", "ऑयल", "आयल", "tel", "oil"},
    "ginger": {"अदरक", "adrak", "ginger"},
    "garlic": {"लहसुन", "लसुन", "lahsun", "garlic"},
    # Common foods outside this recipe, so a mishearing (गाजर -> राजमा) becomes a visible conflict.
    "kidney beans": {"राजमा", "rajma", "rajmah"},
    "onion": {"प्याज़", "प्याज", "pyaaz", "pyaz", "onion"},
    "potato": {"आलू", "aloo", "alu", "potato"},
    "tomato": {"टमाटर", "tamatar", "tomato"},
}

# Foods a camera cannot tell apart are compatible with each other, never a contradiction.
GROUPS = {"cornflour": "white powder", "maida": "white powder", "flour": "white powder", "salt": "white powder",
          "sugar": "white powder", "white powder": "white powder",
          "black pepper": "spice", "chilli powder": "spice", "cardamom": "spice"}

NEGATIONS = {"नहीं", "नही", "मत", "nahi", "nahin", "mat", "don't", "not", "never"}


def compatible(a: str | None, b: str | None) -> bool:
    """Could these be the same food on camera? Same name, same look-alike group, or one is the
    bare kind of the other ("sauce" and "soy sauce")."""
    if a is None or b is None or a == b:
        return True
    if GROUPS.get(a, a) == GROUPS.get(b, b):
        return True
    wa, wb = a.split(), b.split()
    return (len(wa) == 1 and len(wb) > 1 and wb[-1] == wa[0]) or (len(wb) == 1 and len(wa) > 1 and wa[-1] == wb[0])


def certain_food(label: str) -> str | None:
    """The food a label names outright (not a description read as a food); None otherwise."""
    extra = _EXTRA.get()
    if extra and (hit := extra["labels"].get(norm(label))) is not None:
        return hit[0] if hit[1] else None
    words = [w for w in norm(label).replace("-", " ").split()]
    name = _ingredient_in(words)
    return name


def find_ingredients(toks: list[str]) -> list[tuple[int, str]]:
    """(index, ingredient) for each mention; two-word names win over their parts."""
    out, i = [], 0
    while i < len(toks):
        if i + 2 < len(toks) and (name := ingredient_of(f"{toks[i]} {toks[i + 1]} {toks[i + 2]}")):
            out.append((i, name))
            i += 3
            continue
        if i + 1 < len(toks) and (name := ingredient_of(f"{toks[i]} {toks[i + 1]}")):
            out.append((i, name))
            i += 2
            continue
        if (name := ingredient_of(toks[i])):
            out.append((i, name))
        i += 1
    return out


# verb stems -> action kind
VERBS: dict[str, tuple[str, ...]] = {
    "add": ("डाल", "daal", "dal", "मिला", "mila", "ऐड", "एड", "add", "put"),
    "roast": ("भून", "bhun", "bhoon", "रोस्ट", "roast"),
    "fry": ("तल", "फ्राई", "fry"),
    "stir": ("चला", "chala", "हिला", "hila", "मिक्स", "stir", "mix"),
    "cook": ("पका", "paka", "cook", "boil", "उबाल", "ubal"),
    "grate": ("कद्दूकस", "kaddukas", "grate"),
}

STATE_REFS = {norm(w) for w in ("ऐसा", "ऐसी", "ऐसे", "aisa", "aisi", "aise")}
AMOUNT_REFS = {norm(w) for w in ("इतना", "इतनी", "इतने", "थोड़ा", "थोड़ी", "थोड़े",
                                  "itna", "itni", "itne", "thoda", "thodi", "thode")}
# "ye/yah" points at something only when a food follows at once ("ye adrak", "yah sauce ka mixture").
DEICTIC = {norm(w) for w in ("ये", "यह", "ye", "yeh", "yah")}
OBJECT_PRONOUNS = {norm(w) for w in ("इसे", "इसको", "इन्हें", "इनको", "ise", "isko", "inhe", "inko")}
CONDITION_WORDS = {norm(w) for w in ("जब", "jab", "तब", "tab", "when", "until", "तक", "tak")}


def ingredient_of(token: str) -> str | None:
    t = " ".join(norm(x) for x in token.split())
    for name, forms in INGREDIENTS.items():
        if t in {norm(f) for f in forms}:
            return name
    extra = _EXTRA.get()
    return extra["forms"].get(t) if extra else None


# Nouns that start like a verb stem ("मिक्सचर" is a mixture, not "mix").
NOT_VERBS = {norm(w) for w in ("मिक्सचर", "मिक्सर", "mixture", "mixer")}


def verb_of(token: str) -> str | None:
    t = norm(token)
    if t in NOT_VERBS:
        return None
    for kind, stems in VERBS.items():
        if any(t.startswith(norm(s)) for s in stems):
            return kind
    return None


NON_FOOD = {"pouring", "adding", "sprinkling", "showing", "mixing", "stirring", "holding", "dropping",
            "into", "the", "of", "a", "an", "some", "with", "to", "in", "on", "up", "contents", "pan", "kadai", "kadhai", "spoon", "ladle", "hand", "hands", "bowl", "katori", "plate",
            "stove", "flame", "utensil", "vessel", "pot", "lid", "glass", "cup", "jug", "none", "unknown", ""}


def _ingredient_in(words: list[str]) -> str | None:
    for i in range(len(words)):
        if i + 1 < len(words) and (name := ingredient_of(f"{words[i]} {words[i + 1]}")):
            return name
    for w in words:
        if (name := ingredient_of(w)) is not None:
            return name
        if w.endswith("s") and (name := ingredient_of(w[:-1])) is not None:
            return name
    return None


def action_ingredient(action: str) -> str | None:
    """Food named in an action ("pouring salt", "adding white powder"); None if none is named."""
    name = vision_ingredient(action)
    return None if name is None or name.startswith("other:") else name


def vision_ingredient(label: str) -> str | None:
    """Map a free-text vision label to a canonical ingredient.

    'grated carrots' -> 'carrot'; 'onions' -> 'other:onions' (a food we don't track, so it can
    never match a tracked ingredient); 'spoon' -> None (not food).
    """
    extra = _EXTRA.get()
    if extra and (hit := extra["labels"].get(norm(label))) is not None:
        return hit[0]
    words = [w for w in norm(label).replace("-", " ").split()]
    if (name := _ingredient_in(words)) is not None:
        return name
    if "flour" in words:
        return "flour"
    if "powder" in words and "white" in words:
        return "white powder"
    if "powder" in words and ("red" in words or "orange" in words):
        return "chilli powder"
    if "powder" in words and ("black" in words or "grey" in words or "gray" in words):
        return "black pepper"
    content = [w for w in words if w not in NON_FOOD]
    return f"other:{' '.join(content)}" if content else None


POUR_WORDS = ("pour", "pouring", "poured")
ADD_WORDS = ("add", "adding", "sprinkl", "drop", "tip", "spoon in", "put")
STIR_WORDS = ("stir", "stirring", "mix", "mixing", "scrap", "fold")
GESTURE_WORDS = ("gesture", "showing", "holding up", "pinch", "palm", "cupped", "measur", "displaying")


def action_kind(action: str) -> str:
    a = (action or "").casefold()
    if any(w in a for w in POUR_WORDS):
        return "pour"
    if any(w in a for w in GESTURE_WORDS):
        return "gesture"
    if any(w in a for w in ADD_WORDS):
        return "add"
    if any(w in a for w in STIR_WORDS):
        return "stir"
    return "state" if a in ("", "unknown", "none", "idle", "cooking", "simmering", "resting") else "other"
