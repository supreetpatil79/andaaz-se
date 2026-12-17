"""Small, explicit vocabulary for Hindi/Hinglish kitchen speech and for vision labels.

Kept deliberately narrow: anything not listed stays unknown rather than guessed.
"""

from __future__ import annotations

from .speech import norm

INGREDIENTS: dict[str, set[str]] = {
    "carrot": {"गाजर", "gajar", "gaajar", "carrot", "carrots"},
    "milk": {"दूध", "doodh", "dudh", "milk"},
    "ghee": {"घी", "ghee", "ghi"},
    "sugar": {"चीनी", "शक्कर", "cheeni", "chini", "shakkar", "sugar"},
    "cardamom": {"इलायची", "elaichi", "ilaichi", "cardamom"},
    "nuts": {"मेवा", "मेवे", "काजू", "बादाम", "kaju", "badam", "mewa", "nuts", "almonds", "cashews"},
    "khoya": {"खोया", "मावा", "khoya", "mawa"},
    "water": {"पानी", "paani", "pani", "water"},
    # Common foods outside this recipe, so a mishearing (गाजर -> राजमा) becomes a visible conflict.
    "kidney beans": {"राजमा", "rajma", "rajmah"},
    "onion": {"प्याज़", "प्याज", "pyaaz", "pyaz", "onion"},
    "potato": {"आलू", "aloo", "alu", "potato"},
    "tomato": {"टमाटर", "tamatar", "tomato"},
}

# verb stems -> action kind
VERBS: dict[str, tuple[str, ...]] = {
    "add": ("डाल", "daal", "dal", "मिला", "mila", "add", "put"),
    "roast": ("भून", "bhun", "bhoon", "roast", "fry"),
    "stir": ("चला", "chala", "हिला", "hila", "stir", "mix"),
    "cook": ("पका", "paka", "cook", "boil", "उबाल", "ubal"),
    "grate": ("कद्दूकस", "kaddukas", "grate"),
}

STATE_REFS = {norm(w) for w in ("ऐसा", "ऐसी", "ऐसे", "aisa", "aisi", "aise")}
AMOUNT_REFS = {norm(w) for w in ("इतना", "इतनी", "इतने", "थोड़ा", "थोड़ी", "थोड़े",
                                  "itna", "itni", "itne", "thoda", "thodi", "thode")}
CONDITION_WORDS = {norm(w) for w in ("जब", "jab", "तब", "tab", "when", "until", "तक", "tak")}


def ingredient_of(token: str) -> str | None:
    t = norm(token)
    for name, forms in INGREDIENTS.items():
        if t in {norm(f) for f in forms}:
            return name
    return None


def verb_of(token: str) -> str | None:
    t = norm(token)
    for kind, stems in VERBS.items():
        if any(t.startswith(norm(s)) for s in stems):
            return kind
    return None


NON_FOOD = {"pan", "kadai", "kadhai", "spoon", "ladle", "hand", "hands", "bowl", "katori", "plate",
            "stove", "flame", "utensil", "vessel", "pot", "lid", "glass", "cup", "jug", "none", "unknown", ""}


def vision_ingredient(label: str) -> str | None:
    """Map a free-text vision label to a canonical ingredient.

    'grated carrots' -> 'carrot'; 'onions' -> 'other:onions' (a food we don't track, so it can
    never match a tracked ingredient); 'spoon' -> None (not food).
    """
    words = [w for w in norm(label).replace("-", " ").split()]
    for w in words:
        if (name := ingredient_of(w)) is not None:
            return name
        if w.endswith("s") and (name := ingredient_of(w[:-1])) is not None:
            return name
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
