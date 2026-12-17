"""Vocabulary for engine v2: actions, modifiers, states, containers and entity resolution.

Additive to `lexicon` (which engine 0.5.4 still uses unchanged). Nothing here names a recipe or a
timestamp; the lists are general Hindi/Hinglish kitchen speech and plain-English vision labels.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import lexicon
from .speech import norm

# ---------------------------------------------------------------- actions


def _n(*words: str) -> tuple[str, ...]:
    return tuple(norm(w) for w in words)


# kind -> stems. Devanagari stems match only with a verb ending (below), so "कटोरी" (bowl) is not "कट".
ACTIONS: dict[str, tuple[str, ...]] = {
    "add": _n("डाल", "ऐड", "एड", "मिला", "डालें", "add", "put", "daal", "dal", "mila"),
    "pour": _n("उड़ेल", "pour"),
    "cut": _n("कट", "काट", "कतर", "cut", "chop", "slic", "dic", "kaat", "kat"),
    "stir": _n("मिक्स", "चला", "हिला", "stir", "mix", "chala", "hila", "toss"),
    "roast": _n("भून", "भुन", "रोस्ट", "roast", "saute", "sauté", "bhun", "bhoon"),
    "fry": _n("फ्राई", "तल", "fry", "tal"),
    "boil": _n("बॉयल", "उबाल", "boil", "ubaal", "ubal", "simmer"),
    "cook": _n("पका", "कुक", "cook", "paka"),
    "strain": _n("छान", "चान", "strain", "drain", "chhaan", "chaan"),
    "transfer": _n("निकाल", "ट्रांसफर", "transfer", "nikaal", "nikal", "remove"),
    "garnish": _n("गार्निश", "छिड़क", "garnish", "sprinkle", "chhidak"),
    "grate": _n("कद्दूकस", "grate", "kaddukas"),
    "coat": _n("कोट", "coat"),
    "serve": _n("सर्व", "परोस", "serve", "paros"),
}

# Hindi verb endings after a stem: infinitive, imperative, future, participle, conjunctive.
_ENDINGS = _n("", "ना", "ने", "नी", "ें", "ेंगे", "ेंगी", "ेगा", "ेगी", "ूँगी", "ूंगी", "ूँगा", "ूंगा", "ा", "ी", "े",
              "ो", "िए", "िये", "ते", "ती", "ता", "कर", "के", "ाना", "ाने", "ाई", "ाए", "ाएं", "ाएँ", "ाते", "ाती",
              "ाता", "िया", "एं", "एँ", "ए", "ओ", "इए", "ये", "या", "यी", "ई", "एंगे", "एगी", "एगा", "ऊंगी",
              "ऊँगी", "ाओ", "ाइए")
_LATIN_ENDINGS = ("", "s", "ed", "ing", "ting", "ping", "ted", "d", "e", "es", "ped")


def action_of(token: str) -> str | None:
    t = norm(token)
    if t in lexicon.NOT_VERBS:
        return None
    for kind, stems in ACTIONS.items():
        for s in stems:
            if not t.startswith(s):
                continue
            rest = t[len(s):]
            if rest in (_LATIN_ENDINGS if s.isascii() else _ENDINGS):
                return kind
    return None


# What a vision model's action text describes, by keyword (English labels only).
FRAME_ACTIONS: list[tuple[str, tuple[str, ...]]] = [
    ("cut", ("cutting", "chopping", "slicing", "dicing", "cut ", "chop", "slice")),
    ("pour", ("pouring", "pour")),
    ("garnish", ("garnish", "sprinkling", "sprinkle")),
    ("add", ("adding", "add ", "dropping", "putting", "tipping", "spooning", "sliding", "tossing in", "placing")),
    ("strain", ("straining", "draining", "sieving", "strain")),
    ("transfer", ("transferring", "plating", "serving", "scooping", "removing", "taking out", "lifting")),
    ("boil", ("boiling", "simmering", "bubbling")),
    ("fry", ("frying", "deep frying", "deep-frying")),
    ("roast", ("roasting", "sauteing", "sautéing")),
    ("stir", ("stirring", "mixing", "tossing", "folding", "coating", "stir", "mix")),
    ("grate", ("grating",)),
    ("show", ("showing", "holding up", "displaying", "presenting", "pointing", "gesturing", "measuring")),
]


def frame_action(text: str | None) -> str | None:
    """Action kind of a frame; 'idle' when the model saw no action, None when it could not tell."""
    t = f" {(text or '').lower().strip()} "
    if t.strip() in ("", "unknown"):
        return None
    if t.strip() in ("none", "no action", "idle", "nothing"):
        return "idle"
    for kind, keys in FRAME_ACTIONS:
        if any(k in t for k in keys):
            return kind
    return "other"


# Similarity between a spoken action and an observed one.
_RELATED = {
    frozenset(("add", "pour")): 0.9, frozenset(("add", "garnish")): 0.8, frozenset(("pour", "garnish")): 0.5,
    frozenset(("fry", "roast")): 0.9, frozenset(("stir", "roast")): 0.7, frozenset(("stir", "fry")): 0.6,
    frozenset(("stir", "coat")): 0.8, frozenset(("cook", "boil")): 0.8, frozenset(("cook", "fry")): 0.6,
    frozenset(("cook", "roast")): 0.7, frozenset(("cook", "stir")): 0.6, frozenset(("strain", "transfer")): 0.6,
    frozenset(("serve", "transfer")): 0.9, frozenset(("add", "transfer")): 0.4, frozenset(("garnish", "serve")): 0.4,
}


def action_similarity(spoken: str, seen: str) -> float:
    if spoken == seen:
        return 1.0
    return _RELATED.get(frozenset((spoken, seen)), 0.0)


# ---------------------------------------------------------------- modifiers, states, places

MODIFIERS: dict[str, tuple[str, ...]] = {
    "diagonal": _n("डायगनली", "डायगनल", "डायगोनल", "तिरछा", "तिरछे", "diagonal", "diagonally", "tirchha", "slanted", "angled"),
    "long": _n("लंबे", "लंबा", "लम्बे", "lengthwise", "long", "lamba", "lambe"),
    "fine": _n("बारीक", "barik", "baarik", "fine", "finely", "minced"),
    "large": _n("बड़े", "बड़ा", "बड़े-बड़े", "large", "big", "bade", "chunky"),
    "cubes": _n("क्यूब्स", "क्यूब", "cubes", "cube", "cubed", "diced"),
    "slices": _n("स्लाइस", "slices", "sliced", "rings"),
    "thin": _n("पतला", "पतले", "thin", "thinly", "patla"),
}

STATES: dict[str, tuple[str, ...]] = {
    "ready": _n("तैयार", "ready", "taiyar", "done"),
    "thick": _n("गाढ़ा", "गाढ़ी", "गाढ़े", "thick", "gadha", "gaadha"),
    "golden": _n("गोल्डन", "सुनहरा", "सुनहरी", "golden"),
    "brown": _n("ब्राउन", "भूरा", "brown"),
    "crispy": _n("क्रिस्पी", "करारा", "crispy", "crisp", "kurkura"),
    "soft": _n("नरम", "मुलायम", "soft", "naram"),
    "cooked": _n("पक", "कुक", "cooked", "80%"),
    "coated": _n("कोट", "कोटिंग", "coated", "coating"),
    "mixed": _n("मिक्स", "mixed"),
    "glossy": _n("चमकदार", "glossy", "shiny"),
}

# English words a vision model uses for each state.
STATE_VISION: dict[str, tuple[str, ...]] = {
    "ready": ("thick", "cooked", "done", "glossy", "smooth", "mixed", "combined", "ready", "thickened"),
    "thick": ("thick", "thickened", "dense", "viscous", "sticky"),
    "golden": ("golden", "light brown", "golden-brown", "golden brown"),
    "brown": ("brown", "browned", "dark"),
    "crispy": ("crispy", "crisp", "fried", "crunchy"),
    "soft": ("soft", "tender", "mushy"),
    "cooked": ("cooked", "boiled", "tender", "soft", "softened"),
    "coated": ("coated", "covered", "glazed", "sauce on"),
    "mixed": ("mixed", "combined", "coated", "uniform"),
    "glossy": ("glossy", "shiny", "oily"),
}

PLACES: dict[str, tuple[str, ...]] = {
    "kadai": _n("कढ़ाई", "कड़ाई", "कढ़ाही", "पैन", "kadai", "kadhai", "pan", "wok"),
    "bowl": _n("बाउल", "बॉल", "कटोरा", "कटोरी", "कटोरे", "bowl", "katori"),
    "plate": _n("प्लेट", "थाली", "plate", "thali", "platter", "dish"),
    "pot": _n("बर्तन", "पतीला", "पतीले", "pot", "patila", "saucepan", "vessel"),
    "board": _n("बोर्ड", "board"),
    "strainer": _n("छलनी", "strainer", "sieve", "colander", "chhalni"),
}

VISION_PLACES: dict[str, tuple[str, ...]] = {
    "kadai": ("kadai", "kadhai", "wok", "frying pan", "pan", "karahi"),
    "bowl": ("bowl", "katori"),
    "plate": ("plate", "platter", "dish", "thali"),
    "pot": ("pot", "saucepan", "vessel", "pressure cooker"),
    "board": ("board",),
    "strainer": ("strainer", "sieve", "colander"),
}


def place_of_token(token: str) -> str | None:
    t = norm(token)
    return next((k for k, forms in PLACES.items() if t in forms), None)


def vision_place(text: str | None) -> str | None:
    t = f" {(text or '').lower()} "
    for k, keys in VISION_PLACES.items():
        if any(f" {x}" in t for x in keys):
            return k
    return None


def modifier_of(token: str) -> str | None:
    t = norm(token)
    return next((k for k, forms in MODIFIERS.items() if t in forms), None)


def vision_modifier(text: str | None) -> str | None:
    t = (text or "").lower()
    for k, forms in MODIFIERS.items():
        if any(f.isascii() and f in t for f in forms):
            return k
    return None


def state_of(token: str) -> str | None:
    t = norm(token)
    return next((k for k, forms in STATES.items() if t in forms), None)


def state_match(states: set[str], seen: str | None) -> float | None:
    """1.0 if the observed state text matches a spoken state; 0.3 if it is known but different;
    None if either side has nothing to compare."""
    t = (seen or "").lower()
    if not states or not t or t == "unknown":
        return None
    hit = any(any(k in t for k in STATE_VISION.get(s, ())) for s in states)
    return 1.0 if hit else 0.3


# ---------------------------------------------------------------- entities

# Common Indian kitchen foods beyond engine 0.5.4's list. General vocabulary, layered in through
# `lexicon.using` together with the per-video names from api/foods.py.
COMMON_FOODS: dict[str, tuple[str, ...]] = {
    "coriander": ("धनिया", "हरा धनिया", "dhaniya", "dhania", "coriander", "cilantro"),
    "capsicum": ("शिमला मिर्च", "कैप्सिकम", "capsicum", "bell pepper", "bell peppers", "green pepper",
                 "green peppers", "green bell pepper", "green bell peppers", "red bell pepper", "capsicums"),
    "spring onion": ("स्प्रिंग ऑनियन", "हरी प्याज", "spring onion", "spring onions", "scallion"),
    "green chilli": ("हरी मिर्च", "hari mirch", "green chilli", "green chili"),
    "cumin": ("जीरा", "jeera", "cumin"),
    "turmeric": ("हल्दी", "haldi", "turmeric"),
    "garam masala": ("गरम मसाला", "garam masala"),
    "peas": ("मटर", "matar", "peas"),
    "paneer": ("पनीर", "paneer"),
    "rice": ("चावल", "chawal", "rice"),
    "lentils": ("दाल", "dal", "lentils"),
    "wheat flour": ("आटा", "atta", "wheat flour"),
    "gram flour": ("बेसन", "besan", "gram flour"),
    "curd": ("दही", "dahi", "curd", "yogurt", "yoghurt"),
    "butter": ("मक्खन", "बटर", "makhan", "butter"),
    "cream": ("मलाई", "क्रीम", "malai", "cream"),
    "lemon": ("नींबू", "nimbu", "lemon"),
    "mustard seeds": ("राई", "सरसों", "rai", "mustard seeds"),
    "curry leaves": ("करी पत्ता", "curry leaves"),
    "vinegar": ("विनेगर", "सिरका", "vinegar"),
    "soy sauce": ("सोया सॉस", "soy sauce"),
    "tomato sauce": ("टमाटो सॉस", "टोमैटो सॉस", "tomato sauce", "ketchup"),
    "chilli sauce": ("चिली सॉस", "chilli sauce", "chili sauce"),
    "vegetables": ("सब्जी", "सब्जियों", "सब्ज़ियाँ", "सब्जियां", "vegetables"),
}


def base_names():
    """COMMON_FOODS as FoodName records for `lexicon.using`."""
    from .schema import FoodName  # noqa: PLC0415
    return [FoodName(source="spoken", text=f, food=name, certain=True)
            for name, forms in COMMON_FOODS.items() for f in forms]

# Prepared things that are not single ingredients but can be pointed at.
PREPARED: dict[str, tuple[str, ...]] = {
    "gravy": _n("ग्रेवी", "तरी", "gravy", "curry"),
    "sauce": _n("सॉस", "sauce"),
    "masala": _n("मसाला", "masala"),
    "mixture": _n("मिक्सचर", "mixture"),
    "paste": _n("पेस्ट", "paste"),
    "batter": _n("बैटर", "घोल", "batter"),
    "slurry": _n("स्लरी", "slurry"),
    "dough": _n("डो", "dough"),
    "tadka": _n("तड़का", "छौंक", "tadka", "tempering"),
}
# Heads that only say "a preparation of X": the identity is X ("sauce ka mixture" -> sauce).
GENERIC_HEADS = {"mixture", "paste"}
# Things that look alike on camera: compatible, never certain.
WET = {"gravy", "sauce", "masala", "mixture", "paste", "tadka"}
LINKERS_WALI = _n("वाली", "वाला", "वाले", "wali", "wala", "wale")
LINKERS_KA = _n("का", "की", "के", "ka", "ki", "ke")
REL = _n("जो", "jo")
PRONOUN_OBJ = _n("इसे", "इसको", "इन्हें", "इनको", "उसे", "उसको", "ise", "isko", "inhe", "inko", "use", "usko")
PRONOUN_INTO = _n("इसमें", "इसमे", "उसमें", "isme", "ismein")
DEICTIC = _n("ये", "यह", "ye", "yeh", "yah", "these", "this")


def prepared_of(token: str) -> str | None:
    t = norm(token)
    return next((k for k, forms in PREPARED.items() if t in forms), None)


def compatible(a: str | None, b: str | None) -> bool:
    if a is None or b is None or a == b:
        return True
    if a in WET and b in WET:
        return True
    return lexicon.compatible(a, b)


@dataclass
class Entity:
    name: str                 # canonical food or prepared thing
    index: int                # token index of the head
    modifiers: list[str] = field(default_factory=list)
    prepared: bool = False


def entities(toks: list[str]) -> list[Entity]:
    """Foods and prepared things in a token list, with compound nouns resolved to their head.

    "चिली वाली ग्रेवी" -> gravy (modifier chilli). "सॉस का मिक्सचर" -> sauce (a preparation of
    sauce). "गाजर का हलवा" -> halwa if known, else carrot stays a mention of its own.
    """
    norms = [norm(t) for t in toks]
    found: dict[int, tuple[str, int, bool]] = {}  # index -> (name, span, prepared)
    covered: set[int] = set()
    i = 0
    while i < len(toks):
        hit = next(((n, k) for k in (3, 2, 1) if i + k <= len(toks)
                    and (n := lexicon.ingredient_of(" ".join(toks[i:i + k]))) is not None), None)
        if hit:
            found[i] = (hit[0], hit[1], False)
            covered |= set(range(i, i + hit[1]))
            i += hit[1]
            continue
        i += 1
    for i, t in enumerate(toks):
        if i not in covered and (p := prepared_of(t)) is not None:
            found[i] = (p, 1, True)
    heads: list[Entity] = []
    absorbed: set[int] = set()
    for i in sorted(found):
        if i in absorbed:
            continue
        name, span, prep = found[i]
        j = i + span
        # X wali Y -> Y (X modifies)
        if j < len(norms) and norms[j] in LINKERS_WALI:
            k = next((k for k in (j + 1, j + 2) if k in found), None)
            if k is not None:
                absorbed.add(k)
                heads.append(Entity(found[k][0], k, [name], found[k][2]))
                continue
        # X ka Y -> Y, unless Y only says "preparation of" (then X)
        if j < len(norms) and norms[j] in LINKERS_KA:
            k = next((k for k in (j + 1, j + 2, j + 3) if k in found), None)
            if k is not None:
                absorbed.add(k)
                if found[k][0] in GENERIC_HEADS:
                    heads.append(Entity(name, i, [found[k][0]], prep))
                else:
                    heads.append(Entity(found[k][0], k, [name], found[k][2]))
                continue
        heads.append(Entity(name, i, [], prep))
    return heads


def food_of_label(label: str | None) -> str | None:
    """Canonical food for a vision label, longest name first ("green bell peppers" is capsicum,
    not pepper). 'other:...' for an unknown food, None for non-food."""
    if not label:
        return None
    extra = lexicon._EXTRA.get()
    if extra and (hit := extra["labels"].get(norm(label))) is not None:
        return hit[0]
    words = [w for w in norm(label).replace("-", " ").replace(",", " ").split()]
    for k in (4, 3, 2, 1):
        for i in range(0, len(words) - k + 1):
            chunk = " ".join(words[i:i + k])
            for cand in (chunk, chunk[:-1] if chunk.endswith("s") else None):
                if cand and (name := lexicon.ingredient_of(cand)) is not None:
                    return name
    for w in words:
        if (p := prepared_of(w)) is not None:
            return p
    return lexicon.vision_ingredient(label)


def certain_label(label: str | None) -> str | None:
    """The food a label names outright; None if it only describes."""
    if not label:
        return None
    extra = lexicon._EXTRA.get()
    if extra and (hit := extra["labels"].get(norm(label))) is not None:
        return hit[0] if hit[1] else None
    name = food_of_label(label)
    if name is None or name.startswith("other:") or name in ("white powder", "flour") or name in PREPARED:
        return None  # descriptions and prepared look-alikes (gravy, sauce) are never certain identities
    return name
