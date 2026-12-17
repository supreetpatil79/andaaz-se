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
    if a is None or b is None or a == b:
        return True
    return GROUPS.get(a, a) == GROUPS.get(b, b)


def find_ingredients(toks: list[str]) -> list[tuple[int, str]]:
    """(index, ingredient) for each mention; two-word names win over their parts."""
    out, i = [], 0
    while i < len(toks):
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
    "roast": ("भून", "bhun", "bhoon", "roast"),
    "fry": ("तल", "फ्राई", "fry"),
    "stir": ("चला", "chala", "हिला", "hila", "मिक्स", "stir", "mix"),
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
