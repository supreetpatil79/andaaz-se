"""Open-vocabulary food names: one shared name for what was said and what was seen.

The fixed lexicon only knows the foods we listed. Here one text-model call reads what the cook
said and the labels the vision model wrote (the vision model never heard her) and gives both the
same short names, so "टमाटो सॉस", "tomato sauce" and "red sauce" can meet.

A label that names a food is `certain`; a label that only describes ("brown mixture") may be
given a spoken food as a plausible reading, never as certain. Contradictions use certain names
only, so speech can never manufacture a contradiction through this mapping. A failed call leaves
the fixed lexicon in charge.
"""

from __future__ import annotations

import json
import re

from . import bedrock, lexicon
from .schema import FoodName, FrameObs, Utterance

VERSION = "foods-v1"

SYSTEM = """You normalise food names for a home cooking video.
You get (1) lines the cook said, in Hindi or Hinglish, and (2) short labels a separate vision
model wrote for frames; that model never heard the cook.

Return JSON only:
{"spoken":[{"form":"<1-3 words copied exactly from one line>","food":"<name>"}],
 "seen":[{"label":"<a label exactly as given>","food":"<name or null>","certain":true|false}]}

spoken: every food or ingredient the cook names (not the finished dish's title, not pronouns,
not utensils). Copy the form exactly, in the same script.
food names: short, lowercase English, common Indian-English (capsicum, coriander, maida, besan,
khoya). Use one of these existing names whenever it fits: {known}.
A mixture of sauces, or a generic sauce, is "sauce".
seen: one entry per label. If the label names a food, give it with certain=true. If the label
only describes (a colour, "pieces", "mixture", "paste"), you may give a food from the spoken
list that it plausibly is, with certain=false; otherwise null. Never mark a guess certain.
Non-food (pan, spoon, hand, actions with no food) -> null."""


def _labels(frames: list[FrameObs]) -> list[str]:
    seen: dict[str, None] = {}
    for f in frames:
        for x in [*f.ingredients, f.action]:
            x = (x or "").strip()
            if x and x.lower() not in ("none", "unknown") and len(seen) < 200:
                seen.setdefault(x)
    return list(seen)


def normalise(utts: list[Utterance], frames: list[FrameObs], ledger: bedrock.Ledger) -> list[FoodName]:
    if not utts and not frames:
        return []
    lines = "\n".join(f"{u.id}: {u.text}" for u in utts)
    labels = _labels(frames)
    system = SYSTEM.replace("{known}", ", ".join(sorted(lexicon.INGREDIENTS)))
    body = f"LINES\n{lines}\n\nLABELS\n" + "\n".join(labels)
    parts = [VERSION, body]
    try:
        text = bedrock.converse_json(bedrock.TEXT_MODEL, system, [{"text": body}], ledger, "foods", parts, 2500)
        m = re.search(r"\{.*\}", text, re.S)
        data = json.loads(m.group(0) if m else text)
        out = parse(data, utts, labels)
        bedrock.remember(bedrock.TEXT_MODEL, system, parts, text)
        return out
    except bedrock.BudgetExceeded:
        raise
    except Exception:  # noqa: BLE001 - the fixed lexicon still works without this
        return []


def _clean(name: object) -> str | None:
    if not isinstance(name, str):
        return None
    name = re.sub(r"\s+", " ", name.strip().lower())
    return snap(name[:40]) if name and name not in ("null", "none") else None


def snap(name: str) -> str:
    """Reuse a known lexicon name when the model chose a variant: an alias ("gajar"), a plural
    ("onions") or a more specific form ending in a known name ("red chilli powder")."""
    for cand in (name, name[:-1] if name.endswith("s") else name):
        if (known := lexicon.ingredient_of(cand)) is not None:
            return known
    for known in sorted(lexicon.INGREDIENTS, key=len, reverse=True):
        if name.endswith(" " + known):
            return known
    return name


def parse(data: dict, utts: list[Utterance], labels: list[str]) -> list[FoodName]:
    """Keep only spoken forms that really occur in a line and labels that were really given."""
    said = " ".join(lexicon.norm(t) for u in utts for t in u.text.split())
    given = {lexicon.norm(x): x for x in labels}
    out: list[FoodName] = []
    for s in data.get("spoken", []) or []:
        form, food = str(s.get("form", "")).strip(), _clean(s.get("food"))
        nform = " ".join(lexicon.norm(t) for t in form.split())
        if food and nform and 1 <= len(nform.split()) <= 3 and f" {nform} " in f" {said} ":
            out.append(FoodName(source="spoken", text=form, food=food, certain=True))
    for s in data.get("seen", []) or []:
        label = given.get(lexicon.norm(str(s.get("label", ""))))
        food = _clean(s.get("food"))
        if label and food:
            out.append(FoodName(source="seen", text=label, food=food, certain=bool(s.get("certain"))))
    return out
