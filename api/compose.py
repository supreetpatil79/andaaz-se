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

ACTION_EN = {"add": "Add", "roast": "Roast", "stir": "Stir", "cook": "Cook", "grate": "Grate"}
ING_EN = {"carrot": "the carrots", "milk": "the milk", "ghee": "ghee", "sugar": "sugar",
          "cardamom": "cardamom", "nuts": "the nuts", "khoya": "khoya", "water": "water"}


@lru_cache(maxsize=1)
def measures() -> dict:
    return json.loads((Path(__file__).with_name("data") / "measures.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- quantities


def spoken_quantity(quote: str, ingredient: str | None, calibration: dict[str, float]) -> Quantity:
    """Explicit number + unit from the words; grams only via calibration and a cited density."""
    m = measures()
    toks = [norm(t) for t in tokens(quote)]
    text = " ".join(tokens(quote))
    if any(norm(v) in " ".join(toks) for v in m["vague"]):
        return Quantity(text=None, source="unknown", derivation="Said vaguely (e.g. 'thoda sa'); needs the family.")
    numbers = {norm(k): v for k, v in m["numbers"].items()}
    for i, t in enumerate(toks):
        value = numbers.get(t)
        if value is None:
            try:
                value = float(t)
            except ValueError:
                continue
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        for unit, spec in m["units"].items():
            if nxt in {norm(a) for a in spec["aliases"]}:
                q = Quantity(text=f"{tokens(quote)[i]} {tokens(quote)[i + 1]}", value=value, unit=unit, source="spoken")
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
                return q
    return Quantity(text=None, source="unknown", derivation="No amount was said.")


# ---------------------------------------------------------------- contradictions


def conflicts(cue: align.Cue, match: align.Match, evs: list[VisualEvent], win: tuple[int, int],
              frames: list[FrameObs]) -> list[Conflict]:
    """Speech vs vision. Uses every ingredient label of every clear frame in the window."""
    out: list[Conflict] = []
    seen = {lexicon.vision_ingredient(x) for f in frames if win[0] <= f.ms <= win[1]
            and f.visibility >= align.MIN_VISIBILITY and not f.occluded for x in f.ingredients}
    seen.discard(None)
    spoken = cue.ingredient
    if spoken and seen and spoken not in seen:
        others = sorted(i for i in seen if not i.startswith("other:"))
        if others:
            out.append(Conflict(kind="ingredient", speech=spoken,
                                vision=", ".join(others)))
    if cue.kind == "state_before_action" and cue.action_ingredient and match.anchor is None:
        if any(e.kind in ("pour", "add") for e in evs if align._in(e, win)):
            added = sorted({e.ingredient or "something" for e in evs if align._in(e, win) and e.kind in ("pour", "add")})
            out.append(Conflict(kind="action", speech=f"add {cue.action_ingredient}", vision=f"added {', '.join(added)}"))
    return out


# ---------------------------------------------------------------- assembly


def _action_text(cue: align.Cue) -> str:
    if cue.kind == "state_before_action":
        what = ING_EN.get(cue.action_ingredient or "", "the next ingredient")
        cond = ING_EN.get(cue.ingredient or "", "it")
        return f"{ACTION_EN.get(cue.action or 'add', 'Add')} {what} when {cond} look like this"
    if cue.kind == "amount":
        return f"{ACTION_EN.get(cue.action or 'add', 'Add')} {ING_EN.get(cue.ingredient or '', 'this')} — this much"
    return f"{ACTION_EN.get(cue.action or '', 'Then')} {ING_EN.get(cue.action_ingredient or cue.ingredient or '', '')}".strip()


def _question(ev: Evidence, cue: align.Cue, match: align.Match, idx: int) -> Question | None:
    frame = ev.visual.best_frame_id if ev.visual else None
    clip = ev.visual.interval_ms if ev.visual else None
    ing_hi = cue.quote
    if ev.conflicts:
        c = ev.conflicts[0]
        return Question(id=f"q{idx:02d}", evidence_id=ev.id, kind="conflict", frame_id=frame, clip_ms=clip,
                        text_en=f"She seemed to say \"{c.speech}\" but we see {c.vision}. Which was it?",
                        text_hi=f"आपने \"{cue.quote}\" कहा, पर वीडियो में {c.vision} दिख रहा है। सही क्या है?")
    if cue.kind == "state_before_action" and match.status != "linked":
        return Question(id=f"q{idx:02d}", evidence_id=ev.id, kind="cue", frame_id=frame, clip_ms=clip,
                        text_en="When you said \"aisi\", was it this moment? If not, describe how the carrots should look.",
                        text_hi=f"जब आपने कहा \"{ing_hi}\", क्या गाजर ऐसी दिखनी चाहिए? नहीं तो बताइए कैसी।")
    if cue.kind == "amount" and ev.quantity.source == "unknown":
        return Question(id=f"q{idx:02d}", evidence_id=ev.id, kind="quantity", frame_id=frame, clip_ms=clip,
                        text_en=f"How much {ING_EN.get(cue.ingredient or '', 'of it')} is \"{cue.quote}\"? A spoon, a katori, or grams?",
                        text_hi=f"\"{cue.quote}\" — कितना? चम्मच, कटोरी या ग्राम में बताइए।")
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
            score=m.score, uncertainty=list(m.uncertainty), conflicts=conflicts(cue, m, evs, win, frames), reason=m.reason)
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
        if (q := _question(ev, cue, m, len(questions))) is not None:
            questions.append(q)
        for ing in {cue.ingredient, cue.action_ingredient} - {None}:
            entry = ingredients.setdefault(ing, Ingredient(name=ing, quantity=Quantity(), evidence_ids=[]))
            entry.evidence_ids.append(ev.id)
            target = cue.action_ingredient if cue.kind == "state_before_action" else cue.ingredient
            if ing == target and ev.quantity.source != "unknown":
                entry.quantity = ev.quantity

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
    return steps, evidence, list(ingredients.values()), questions


def apply_confirmations(evidence: list[Evidence], steps: list[Step], ingredients: list[Ingredient],
                        confirmations: dict[str, dict]) -> None:
    """Family answers update the recipe without erasing the original evidence."""
    for ev in evidence:
        c = confirmations.get(ev.id)
        if not c:
            continue
        ev.confirmation.status, ev.confirmation.value, ev.confirmation.at = c["status"], c.get("value"), c["at"]
        if c.get("kind") == "quantity" and c.get("value"):
            ev.quantity = Quantity(text=c["value"], source="family", derivation="Confirmed by family")
            for ing in ingredients:
                if ev.id in ing.evidence_ids:
                    ing.quantity = ev.quantity
        step = next(s for s in steps if s.evidence_id == ev.id)
        if step.status in ("needs_confirmation", "conflict") and c["status"] == "family_confirmed":
            step.reason = f"Family confirmed. Original: {step.reason}"
