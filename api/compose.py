"""Evidence records, steps, quantities, contradictions and Puchho Dadi questions.

Everything here is deterministic. Steps are assembled from matches and validated against the
source ids; nothing is added from general recipe knowledge, and a missing quantity stays unknown.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from . import align, lexicon
from .schema import (Clips, Conflict, Evidence, FrameObs, Ingredient, Quantity, Question,
                     SpeechEvidence, Step, Utterance, VisualEvent, VisualEvidence, Word)
from .speech import norm, tokens

ACTION_EN = {"add": "Add", "roast": "Roast", "fry": "Fry", "stir": "Stir", "cook": "Cook", "grate": "Grate"}
ING_HI = {"carrot": "गाजर", "milk": "दूध", "ghee": "घी", "sugar": "चीनी", "cardamom": "इलायची",
          "nuts": "मेवे", "khoya": "खोया", "water": "पानी"}
ING_EN = {"carrot": "the carrots", "milk": "the milk", "ghee": "ghee", "sugar": "sugar",
          "cardamom": "cardamom", "nuts": "the nuts", "khoya": "khoya", "water": "water"}


@lru_cache(maxsize=1)
def measures() -> dict:
    return json.loads((Path(__file__).with_name("data") / "measures.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- quantities


def _convert(value: float, unit: str, text: str, ingredient: str | None, calibration: dict[str, float]) -> Quantity:
    m = measures()
    spec = m["units"][unit]
    q = Quantity(text=text, value=value, unit=unit, source="spoken")
    if "g" in spec:
        q.grams, q.derivation = value * spec["g"], "spoken weight"
        return q
    ml = spec.get("ml") or calibration.get(unit)
    dens = m["density_g_per_ml"].get(ingredient or "")
    if ml and dens:
        q.grams = round(value * ml * dens["value"])
        origin = "spoken volume" if "ml" in spec else f"family-calibrated {unit} = {ml:g} ml"
        q.derivation = f"{value:g} × {ml:g} ml ({origin}) × {dens['value']} g/ml ({dens['source']})"
    elif spec.get("calibrate") and not ml:
        q.derivation = f"'{unit}' not calibrated; grams not computed."
    elif ml:
        q.derivation = f"{value:g} × {ml:g} ml; no cited density for {ingredient or 'this'}, so no grams."
    return q


def _amount_before(raw: list[str], idx: int, calibration: dict[str, float], ingredient: str | None) -> Quantity | None:
    """Number + unit, or a vague amount word, in the three tokens before an ingredient mention."""
    m = measures()
    toks = [norm(t) for t in raw]
    numbers = {norm(k): v for k, v in m["numbers"].items()}
    vague = {norm(v) for v in m["vague"]}
    units = {norm(a): u for u, spec in m["units"].items() for a in spec["aliases"]}
    lo = max(0, idx - 3)
    for i in range(idx - 1, lo - 1, -1):
        if toks[i] in units and i > 0:
            n = toks[i - 1]
            value = numbers.get(n)
            if value is None:
                try:
                    value = float(n)
                except ValueError:
                    value = None
            if value is not None:
                return _convert(value, units[toks[i]], f"{raw[i - 1]} {raw[i]}", ingredient, calibration)
    if any(t in vague for t in toks[lo:idx]):
        said = next(raw[i] for i in range(lo, idx) if toks[i] in vague)
        return Quantity(text=None, source="unknown", derivation=f"Said vaguely (\"{said}\"); needs the family.")
    return None


def spoken_quantities(quote: str, calibration: dict[str, float]) -> dict[str, Quantity]:
    """Amount for each ingredient mentioned, from the words right before it."""
    raw = tokens(quote)
    out: dict[str, Quantity] = {}
    for idx, name in lexicon.find_ingredients(raw):
        q = _amount_before(raw, idx, calibration, name)
        if q is not None and (name not in out or out[name].source == "unknown"):
            out[name] = q
    return out


def spoken_quantity(quote: str, ingredient: str | None, calibration: dict[str, float]) -> Quantity:
    """The amount said for one ingredient (or the first amount said, if none is named)."""
    found = spoken_quantities(quote, calibration)
    if ingredient in found:
        return found[ingredient]
    if ingredient is None and found:
        return next(iter(found.values()))
    raw = tokens(quote)
    q = _amount_before(raw + ["_"], len(raw), calibration, ingredient)
    if q is not None and q.source == "spoken":
        return q
    if any(norm(v) in " ".join(norm(t) for t in raw) for v in measures()["vague"]):
        return Quantity(text=None, source="unknown", derivation="Said vaguely (e.g. 'thoda sa'); needs the family.")
    return Quantity(text=None, source="unknown", derivation="No amount was said.")


# ---------------------------------------------------------------- contradictions


def conflicts(cue: align.Cue, match: align.Match, evs: list[VisualEvent], win: tuple[int, int],
              frames: list[FrameObs], mentioned: set[str] | None = None) -> list[Conflict]:
    """Speech vs vision, on positive evidence only.

    An ingredient conflict needs both: the food she named is not seen in any clear frame near
    her words (not even as a plausible reading), and a food is clearly *named* by the vision
    model that she has not mentioned anywhere up to that point. Not seeing something is never
    enough: water in a side bowl, or a food just off frame, is not a contradiction.
    """
    out: list[Conflict] = []
    clear = [f for f in frames if win[0] <= f.ms <= win[1] and f.visibility >= align.MIN_VISIBILITY and not f.occluded]
    seen = {lexicon.vision_ingredient(x) for f in clear for x in f.ingredients}
    seen |= {lexicon.action_ingredient(f.action) for f in clear}
    seen = {x for x in seen if x and not x.startswith("other:")}
    named = {lexicon.certain_food(x) for f in clear for x in [*f.ingredients, f.action]}
    named = {x for x in named if x and not x.startswith("other:")}
    said = set(mentioned or set()) | ({cue.ingredient, cue.action_ingredient, *cue.also} - {None})
    unexpected = sorted(x for x in named if not any(lexicon.compatible(x, m) for m in said))
    spoken = cue.ingredient
    if spoken and unexpected and not any(lexicon.compatible(spoken, x) for x in seen):
        out.append(Conflict(kind="ingredient", speech=spoken, vision=", ".join(unexpected)))
    if cue.kind == "state_before_action" and cue.action_ingredient and match.anchor is None:
        added = sorted({e.ingredient for e in evs if align._in(e, win) and e.kind in ("pour", "add") and e.ingredient
                        and lexicon.certain_food(e.action) and not any(lexicon.compatible(e.ingredient, m) for m in said)})
        if added:
            out.append(Conflict(kind="action", speech=f"add {cue.action_ingredient}", vision=f"added {', '.join(added)}"))
    return out


# ---------------------------------------------------------------- assembly


def _mentioned(utts: list[Utterance]) -> set[str]:
    """Every food she names anywhere in the video. Narration leads and lags the action, so a food
    she names at any point is not a surprise on screen."""
    return {n for u in utts for _, n in lexicon.find_ingredients(tokens(u.text))}


def _en(name: str | None, default: str) -> str:
    return ING_EN.get(name or "") or (f"the {name}" if name else default)


def _action_text(cue: align.Cue) -> str:
    if cue.kind == "state_before_action":
        what = _en(cue.action_ingredient, "the next ingredient")
        cond = _en(cue.ingredient, "it")
        if cue.action_ingredient and cue.action_ingredient == cue.ingredient:
            return f"{ACTION_EN.get(cue.action or 'add', 'Add')} {what} once it looks like this"
        return f"{ACTION_EN.get(cue.action or 'add', 'Add')} {what} when {cond} look like this"
    if cue.kind == "state":
        foods = " and ".join(_en(f, "it").removeprefix("the ") for f in (cue.ingredient, *cue.also) if f)
        verb = ACTION_EN.get(cue.action or "", "")
        return f"{verb} the {foods} — like this".strip() if verb else f"The {foods} — like this"
    if cue.kind == "amount":
        return f"{ACTION_EN.get(cue.action or 'add', 'Add')} {_en(cue.ingredient, 'this')} — this much"
    return f"{ACTION_EN.get(cue.action or '', 'Then')} {_en(cue.action_ingredient or cue.ingredient, '')}".strip()


def _question(ev: Evidence, cue: align.Cue, match: align.Match, status: str, idx: int) -> Question | None:
    """One question for every step the video could not settle on its own."""
    frame = ev.visual.best_frame_id if ev.visual else None
    clip = ev.visual.interval_ms if ev.visual else None
    ref = (ev.speech.ref_word or "").strip(".,।") if ev.speech else ""
    qid = f"q{idx:02d}"
    if ev.conflicts:
        c = ev.conflicts[0]
        return Question(id=qid, evidence_id=ev.id, kind="conflict", frame_id=frame, clip_ms=clip,
                        text_en=f"It sounded like \"{c.speech}\", but the video shows {c.vision}. Which was it?",
                        text_hi=f"आवाज़ में \"{c.speech}\" सुनाई दिया, पर वीडियो में {c.vision} दिख रहा है। सही क्या है?")
    if cue.kind == "state_before_action" and status != "linked":
        what_en = ING_EN.get(cue.ingredient or "", "it")
        what_hi = {"carrot": "गाजर"}.get(cue.ingredient or "", "वह")
        if frame:
            return Question(id=qid, evidence_id=ev.id, kind="cue", frame_id=frame, clip_ms=clip,
                            text_en=f"When you said \"{ref or 'aisi'}\", is this how {what_en} should look?",
                            text_hi=f"जब आपने \"{ref or 'ऐसी'}\" कहा, क्या {what_hi} ऐसी दिखनी चाहिए?")
        return Question(id=qid, evidence_id=ev.id, kind="cue", frame_id=None, clip_ms=None,
                        text_en=f"We couldn't see {what_en} clearly. When you said \"{ref or 'aisi'}\", how should they look?",
                        text_hi=f"वीडियो में {what_hi} साफ़ नहीं दिखी। \"{ref or 'ऐसी'}\" यानी कैसी दिखनी चाहिए?")
    if cue.kind == "amount" and ev.quantity.source == "unknown":
        return Question(id=qid, evidence_id=ev.id, kind="quantity", frame_id=frame, clip_ms=clip,
                        text_en=f"How much {ING_EN.get(cue.ingredient or '', 'of it')} is \"{ref or 'this much'}\"? A spoon, a katori, or grams?",
                        text_hi=f"\"{ref or 'इतना'}\" यानी कितना? चम्मच, कटोरी या ग्राम में बताइए।")
    if status in ("speech_only", "needs_confirmation"):
        return Question(id=qid, evidence_id=ev.id, kind="cue", frame_id=frame, clip_ms=clip,
                        text_en="We heard this step but couldn't see it. Is there anything to watch for?",
                        text_hi="यह बात सुनाई दी पर दिखी नहीं। इसमें किस बात का ध्यान रखना है?")
    return None


def compose(utts: list[Utterance], words: list[Word], frames: list[FrameObs], matches: list[align.Match],
            evs: list[VisualEvent], duration_ms: int, boundaries: list[int],
            calibration: dict[str, float] | None = None, meanings: dict[str, str] | None = None
            ) -> tuple[list[Step], list[Evidence], list[Ingredient], list[Question]]:
    calibration = calibration or {}
    meanings = meanings or {}
    by_utt = {u.id: u for u in utts}
    frame_ids = {f.id for f in frames}
    word_ids = {w.id for w in words}
    evidence: list[Evidence] = []
    steps: list[Step] = []
    questions: list[Question] = []
    ingredients: dict[str, Ingredient] = {}

    said_anywhere = _mentioned(utts)
    for i, m in enumerate(matches):
        cue, u = m.cue, by_utt[m.cue.utterance_id]
        assert set(cue.word_ids) <= word_ids, "cue references unknown words"
        ref = next((w for w in words if w.id == cue.ref_word_id), None)
        speech = SpeechEvidence(quote=u.text, meaning=meanings.get(u.id), word_ids=cue.word_ids,
                                interval_ms=(u.start_ms, u.end_ms), ref_word=ref.text if ref else None,
                                ref_ms=cue.speech_ms if ref else None)
        visual = None
        if m.event is not None:
            assert set(m.event.frame_ids) <= frame_ids, "event references unknown frames"
            visual = VisualEvidence(frame_ids=m.event.frame_ids, interval_ms=m.event.interval_ms,
                                    best_frame_id=m.event.best_frame_id, cue=m.event.state if m.event.state != "unknown" else None)
        win = align.window(cue, boundaries, duration_ms)
        ref_ms = (cue.speech_ms[0] + cue.speech_ms[1]) // 2
        same_time = min(frames, key=lambda f: abs(f.ms - ref_ms)).id if frames else None
        ev = Evidence(
            id=f"ev{i:02d}", speech=speech, visual=visual, same_time_frame_id=same_time,
            offset_ms=(visual.interval_ms[0] - cue.speech_ms[0]) if visual else None,
            quantity=spoken_quantity(u.text, cue.ingredient if cue.kind != "state_before_action" else cue.action_ingredient, calibration),
            score=m.score, uncertainty=list(m.uncertainty), conflicts=conflicts(cue, m, evs, win, frames, said_anywhere), reason=m.reason)
        status = m.status
        if ev.conflicts:
            status = "conflict"
            ev.uncertainty.append("speech_vision_conflict")
        if visual is None and status == "linked":
            status = "speech_only"
        see = align.see_clip(m, duration_ms) if (visual and status == "linked") else None
        hear = align.hear_clip(m, u, duration_ms)
        for iv in (see, hear):
            assert iv is None or 0 <= iv[0] < iv[1] <= duration_ms
        evidence.append(ev)
        steps.append(Step(index=0, action=_action_text(cue), subject=cue.ingredient, evidence_id=ev.id, status=status,
                          reason=m.reason or "", clips=Clips(see_ms=see, hear_ms=hear)))
        if (q := _question(ev, cue, m, status, len(questions))) is not None:
            questions.append(q)
        amounts = spoken_quantities(u.text, calibration)
        # The cue's own foods, plus any food said with an explicit amount ("3 tablespoon cornflour").
        # A passing mention ("the salt went into the water") is not an ingredient.
        mentioned = {n for n, q in amounts.items() if q.source == "spoken"} | ({cue.ingredient, cue.action_ingredient} - {None})
        for ing in sorted(mentioned):
            entry = ingredients.setdefault(ing, Ingredient(name=ing, quantity=Quantity(), evidence_ids=[]))
            if ev.id not in entry.evidence_ids:
                entry.evidence_ids.append(ev.id)
            q = amounts.get(ing)
            if q is not None and q.source != "unknown" and entry.quantity.source == "unknown":
                entry.quantity = q

    # Order by what was observed: a step whose visual evidence came first goes first, even if the
    # words came later. Unlinked steps keep their spoken position.
    def when(s: Step) -> int:
        ev = next(e for e in evidence if e.id == s.evidence_id)
        anchor = next((m.anchor for m in matches if f"ev{matches.index(m):02d}" == ev.id), None)
        if anchor is not None:
            return anchor.interval_ms[0]
        return ev.visual.interval_ms[0] if ev.visual else ev.speech.interval_ms[0]

    steps.sort(key=when)
    for n, s in enumerate(steps, 1):
        s.index = n
    asked = {q.evidence_id for q in questions if q.kind == "quantity"}
    for ing in ingredients.values():
        if ing.quantity.source == "unknown" and not asked & set(ing.evidence_ids):
            ev_id = ing.evidence_ids[0]
            ev = next(e for e in evidence if e.id == ev_id)
            name = {"carrot": "carrots"}.get(ing.name, ing.name)
            questions.append(Question(
                id=f"q{len(questions):02d}", evidence_id=ev_id, kind="quantity",
                frame_id=ev.visual.best_frame_id if ev.visual else None, clip_ms=None, subject=ing.name,
                text_en=f"How much {name} went in? Say it the way she measures: spoons, katoris, a litre, or grams.",
                text_hi=f"{ING_HI.get(ing.name, ing.name)} कितना लिया? चम्मच, कटोरी, लीटर या ग्राम में बताइए।"))
    return steps, evidence, list(ingredients.values()), questions


def apply_answers(evidence: list[Evidence], steps: list[Step], ingredients: list[Ingredient],
                  questions: list[Question], answers: dict[str, dict]) -> None:
    """Family answers update the recipe without erasing the original evidence.

    `answers` maps question id -> {"status", "value", "at"}.
    """
    by_ev = {e.id: e for e in evidence}
    for q in questions:
        a = answers.get(q.id)
        if not a:
            continue
        ev = by_ev[q.evidence_id]
        if q.kind == "quantity":
            qty = Quantity(text=a.get("value"), source="family", derivation="Confirmed by family")
            target = q.subject
            if target is None:
                ev.quantity = qty
                target = next((g.name for g in ingredients if ev.id in g.evidence_ids and
                               g.quantity.source == "unknown"), None)
            for g in ingredients:
                if g.name == target:
                    g.quantity = qty
            if q.subject is not None:
                continue
        ev.confirmation.status, ev.confirmation.value, ev.confirmation.at = a["status"], a.get("value"), a["at"]
        step = next(s for s in steps if s.evidence_id == ev.id)
        if step.status in ("needs_confirmation", "conflict", "speech_only"):
            step.reason = f"Family confirmed. Original: {step.reason}"
