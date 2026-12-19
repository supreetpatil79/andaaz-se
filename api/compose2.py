"""Engine v2 composition: steps, evidence, event-aware contradictions and questions.

Contradictions need affirmative, incompatible evidence:
- "add X" while a clearly named, different food is being added and nothing like X is, or
- "X looks like this" while the scene clearly shows a different food that she never names, and
  nothing like X is seen.
A food that is simply present (already in the pan) is never a contradiction. A food clearly seen
going in that she never names is a possible omission: asked about, not flagged as a conflict.
"""

from __future__ import annotations

from . import compose as v1
from . import lexicon2
from .ground2 import Event, Result, events, mentioned_foods, named_in, to_candidate
from .instructions import Instruction
from .schema import (Clips, Conflict, Evidence, FrameObs, Ingredient, Quantity, Question, Score,
                     SpeechEvidence, Step, Utterance, VisualEvidence, Word)

ACTION_EN = {"add": "Add", "pour": "Pour in", "cut": "Cut", "stir": "Mix", "roast": "Roast", "fry": "Fry",
             "boil": "Boil", "cook": "Cook", "strain": "Strain", "transfer": "Take out", "garnish": "Garnish with",
             "grate": "Grate", "coat": "Coat", "serve": "Serve"}
MOD_EN = {"diagonal": "diagonally", "long": "lengthwise", "fine": "finely", "large": "in big pieces",
          "cubes": "into cubes", "slices": "into slices", "thin": "thinly"}
STATUS = {"verified": "linked", "suggested": "suggested", "unresolved": "needs_confirmation"}
ADDING, REMOVING = {"add", "pour", "garnish"}, {"strain", "transfer"}
TRANSFORMING = {"cut", "stir", "fry", "roast", "boil", "grate"}
CONFLICT_BEFORE_MS, CONFLICT_AFTER_MS = 6_000, 12_000
MIN_NAMED = 2  # a contradicting food must be named in at least two frames, not one misreading


def event_status(e: Event) -> str:
    if e.action in ADDING:
        return "being_added"
    if e.action in REMOVING:
        return "being_removed"
    if e.action in TRANSFORMING:
        return "being_transformed"
    return "present" if e.action in ("idle", "show", "other") else "unknown"


def _the(name: str | None) -> str:
    return f"the {name}" if name else "it"


def step_text(ins: Instruction) -> str:
    if ins.negated:
        return "Check the cook’s wording before continuing"
    if ins.anchor_action:
        what = ins.anchor_entity or "the next ingredient"
        if ins.anchor_entity and ins.anchor_entity == ins.entity:
            return f"{ACTION_EN.get(ins.anchor_action, 'Add')} {_the(what)} once it looks like this"
        return f"{ACTION_EN.get(ins.anchor_action, 'Add')} {_the(what) if ins.anchor_entity else what} once {_the(ins.entity)} looks like this"
    tail = {"amount": " — this much", "state": " — like this", "deictic": " — like this"}.get(ins.pointer or "", "")
    if ins.action:
        verb = ACTION_EN.get(ins.action, ins.action.capitalize())
        obj = ins.entity if ins.action == "garnish" and ins.entity else _the(ins.entity)
        mod = " " + " ".join(MOD_EN.get(m, m) for m in ins.modifiers) if ins.modifiers else ""
        return f"{verb} {obj}{mod}{tail}".strip()
    states = ", ".join(sorted(ins.states))
    return f"{_the(ins.entity).capitalize()}" + (f" — {states}" if states else "") + (tail or " — like this")


def contradictions(ins: Instruction, evs: list[Event], ref_shot: int, said: set[str]) -> list[Conflict]:
    if not ins.entity or ins.entity_source != "said":
        return []
    lo, hi = ins.ref_ms - CONFLICT_BEFORE_MS, ins.ref_ms + CONFLICT_AFTER_MS
    near = [e for e in evs if e.interval[1] >= lo and e.interval[0] <= hi and abs(e.shot - ref_shot) <= 1]
    like_x = [e for e in near if (e.food and not e.food.startswith("other:") and lexicon2.compatible(e.food, ins.entity))
              or any(lexicon2.compatible(x, ins.entity) for x in e.foods)]
    if like_x:
        return []
    if ins.action in ADDING or ins.pointer == "amount":
        added = sorted({e.food for e in near if event_status(e) == "being_added" and e.certain and e.food
                        and not lexicon2.compatible(e.food, ins.entity) and named_in(e, e.food) >= MIN_NAMED})
        return [Conflict(kind="ingredient", speech=ins.entity, vision=", ".join(added))] if added else []
    if ins.pointer in ("state", "deictic") or ins.anchor_action:
        shown = sorted({e.food for e in near if e.certain and e.food and event_status(e) in ("present", "being_transformed")
                        and not any(lexicon2.compatible(e.food, m) for m in said) and named_in(e, e.food) >= MIN_NAMED})
        return [Conflict(kind="ingredient", speech=ins.entity, vision=", ".join(shown))] if shown else []
    return []


def omissions(evs: list[Event], said: set[str]) -> list[tuple[Event, str]]:
    out, seen = [], set()
    for e in evs:
        if event_status(e) == "being_added" and e.certain and e.food and e.food not in seen \
                and named_in(e, e.food) >= MIN_NAMED \
                and not any(lexicon2.compatible(e.food, m) for m in said):
            seen.add(e.food)
            out.append((e, e.food))
    return out


def _see(interval: tuple[int, int], anchor: Event | None, duration_ms: int) -> tuple[int, int]:
    s, e = interval
    end = max(e + 1_500, s + 3_000)
    if anchor is not None:
        end = min(end, anchor.interval[0] - 150)
    end = max(s + 200, min(end, duration_ms))
    return (max(0, s - 500), end)


def compose(instrs: list[Instruction], results: list[Result], utts: list[Utterance], words: list[Word],
            frames: list[FrameObs], duration_ms: int, meanings: dict[str, str] | None = None,
            calibration: dict[str, float] | None = None
            ) -> tuple[list[Step], list[Evidence], list[Ingredient], list[Question]]:
    meanings, calibration = meanings or {}, calibration or {}
    by_utt = {u.id: u for u in utts}
    by_word = {w.id: w for w in words}
    evs = events(frames)
    said = mentioned_foods([u.text for u in utts] + [a for u in utts for a in u.alternatives])
    steps: list[Step] = []
    evidence: list[Evidence] = []
    questions: list[Question] = []
    ingredients: dict[str, Ingredient] = {}

    def nearest_frame(ms: int) -> str | None:
        return min(frames, key=lambda f: abs(f.ms - ms)).id if frames else None

    for n, (ins, res) in enumerate(zip(instrs, results)):
        u = by_utt[ins.utterance_id]
        ref = by_word.get(ins.ref_word_id) if ins.ref_word_id else None
        speech = SpeechEvidence(quote=u.text, meaning=None if ins.negated else meanings.get(u.id), word_ids=ins.word_ids,
                                interval_ms=(u.start_ms, u.end_ms), ref_word=ref.text if ref else None,
                                ref_ms=(ref.start_ms, ref.end_ms) if ref else None)
        cands = [to_candidate(m) for m in res.moments]
        shown = cands if res.level != "unresolved" else []
        visual = None
        if res.level == "verified":
            c = cands[0]
            visual = VisualEvidence(frame_ids=c.frame_ids, interval_ms=c.interval_ms, best_frame_id=c.best_frame_id,
                                    cue=res.moments[0].best.event.state or None)
        ref_ev_shot = min(evs, key=lambda e: abs(e.interval[0] - ins.ref_ms)).shot if evs else 0
        conf = contradictions(ins, evs, ref_ev_shot, said)
        top = res.moments[0].best if res.moments else None
        sc = None
        if top is not None:
            content = [v for k in ("action", "ingredient", "state") if (v := top.channels[k].value) is not None]
            sc = Score(total=top.total, semantic=round(sum(content) / len(content), 3) if content else 0.0,
                       visibility=top.channels["visibility"].value or 0.0,
                       sequence=top.channels["sequence"].value if top.channels["sequence"].value is not None else 1.0,
                       proximity=top.channels["temporal"].value or 0.0, margin=res.margin)
        target = ins.anchor_entity if ins.anchor_action else ins.entity
        qty = v1.spoken_quantity(u.text, target, calibration) if target else Quantity(derivation="No food named.")
        ev = Evidence(
            id=f"ev{n:02d}", speech=speech, visual=visual, same_time_frame_id=nearest_frame(ins.ref_ms),
            offset_ms=(visual.interval_ms[0] - ins.ref_ms) if visual else None, quantity=qty, score=sc,
            uncertainty=[] if res.level == "verified" else [res.level], conflicts=conf, reason=res.reason,
            level=res.level, level_before_verify=res.level, candidates=shown, claim=ins.claim)
        status = STATUS[res.level]
        if res.level == "unresolved" and not res.moments:
            status = "speech_only"
        if conf:
            status = "conflict"
            ev.uncertainty.append("speech_vision_conflict")
        see = _see(visual.interval_ms, res.anchor, duration_ms) if visual else None
        hear = (max(0, u.start_ms - 200), min(duration_ms, u.end_ms + 300))
        evidence.append(ev)
        steps.append(Step(index=0, action=step_text(ins), subject=ins.entity, evidence_id=ev.id, status=status,
                          reason=res.reason, clips=Clips(see_ms=see, hear_ms=hear)))
        if ins.negated:
            ev.uncertainty.append("possible_negation")
            steps[-1].status = "needs_confirmation"
            continue
        amounts = v1.spoken_quantities(u.text, calibration)
        foods = {k for k, q in amounts.items() if q.source == "spoken"}
        for x in (ins.entity, ins.anchor_entity):
            if x and not lexicon2.prepared_of(x) and x not in lexicon2.PREPARED and x != "vegetables":
                foods.add(x)
        for name in sorted(foods):
            g = ingredients.setdefault(name, Ingredient(name=name, quantity=Quantity(), evidence_ids=[]))
            if ev.id not in g.evidence_ids:
                g.evidence_ids.append(ev.id)
            q = amounts.get(name)
            if q is not None and q.source != "unknown" and g.quantity.source == "unknown":
                g.quantity = q

    contradicted = {x.strip() for e in evidence for c in e.conflicts if c.kind == "ingredient" for x in c.vision.split(",")}
    for e, food in omissions(evs, said):
        if not evidence:
            break
        if food in contradicted:
            continue  # already asked about as a contradiction
        near = min(evidence, key=lambda x: abs(x.speech.interval_ms[0] - e.interval[0]))
        near.conflicts.append(Conflict(kind="omission", speech="not mentioned", vision=f"{food} added at {e.interval[0] / 1000:.1f} s"))
        questions.append(Question(
            id="", evidence_id=near.id, kind="omission", frame_id=e.best_frame_id, clip_ms=e.interval, subject=food,
            text_en=f"We saw {food} going in at {e.interval[0] / 1000:.0f} s, but it wasn't mentioned. Is it part of the recipe, and how much?",
            text_hi=f"{e.interval[0] / 1000:.0f} सेकंड पर {food} डलता दिखा, पर बोला नहीं गया। क्या यह रेसिपी में है, और कितना?"))

    refresh_questions(steps, evidence, questions)

    def when(s: Step) -> int:
        ev = next(e for e in evidence if e.id == s.evidence_id)
        return ev.visual.interval_ms[0] if ev.visual else ev.speech.interval_ms[0]

    steps.sort(key=when)
    for k, s in enumerate(steps, 1):
        s.index = k
    asked = {q.evidence_id for q in questions if q.kind == "quantity"}
    for g in ingredients.values():
        if g.quantity.source == "unknown" and not asked & set(g.evidence_ids):
            questions.append(Question(
                id="", evidence_id=g.evidence_ids[0], kind="quantity", frame_id=None, clip_ms=None, subject=g.name,
                text_en=f"How much {g.name} went in? Say it the way she measures: spoons, katoris, a litre, or grams.",
                text_hi=f"{g.name} कितना लिया? चम्मच, कटोरी, लीटर या ग्राम में बताइए।"))
    for k, q in enumerate(questions):
        q.id = f"q{k:02d}"
    return steps, evidence, list(ingredients.values()), questions


def refresh_questions(steps: list[Step], evidence: list[Evidence], questions: list[Question]) -> None:
    """(Re)build the per-step questions from each step's current level; keeps other questions."""
    keep = [q for q in questions if q.kind in ("omission",) or (q.kind == "quantity" and q.subject)]
    questions[:] = keep
    for s in steps:
        ev = next(e for e in evidence if e.id == s.evidence_id)
        quote = ev.speech.quote if ev.speech else ""
        short = quote if len(quote) <= 60 else quote[:57] + "…"
        real = [c for c in ev.conflicts if c.kind != "omission"]
        if "possible_negation" in ev.uncertainty:
            questions.append(Question(id="", evidence_id=ev.id, kind="cue", frame_id=None, clip_ms=None,
                                      text_en=f'“{short}” — what should we avoid, or wait for?',
                                      text_hi=f'“{short}” — क्या नहीं करना है या कब तक रुकना है?'))
        elif real:
            c = real[0]
            questions.append(Question(id="", evidence_id=ev.id, kind="conflict",
                                      frame_id=ev.candidates[0].best_frame_id if ev.candidates else None, clip_ms=None,
                                      text_en=f"It sounded like \"{c.speech}\", but the video clearly shows {c.vision}. Which was it?",
                                      text_hi=f"आवाज़ में \"{c.speech}\" सुनाई दिया, पर वीडियो में {c.vision} दिख रहा है। सही क्या है?"))
        elif ev.level == "suggested" and ev.candidates:
            questions.append(Question(id="", evidence_id=ev.id, kind="choose", frame_id=ev.candidates[0].best_frame_id,
                                      clip_ms=ev.candidates[0].interval_ms, options=[c.best_frame_id for c in ev.candidates],
                                      text_en=f"Which moment shows \"{short}\"? Pick one, or say none.",
                                      text_hi=f"\"{short}\" — इनमें से कौन सा पल सही है? या कोई नहीं?"))
        elif ev.level == "unresolved":
            questions.append(Question(id="", evidence_id=ev.id, kind="cue", frame_id=None, clip_ms=None,
                                      text_en="We heard this but couldn't see it clearly. What should we watch for?",
                                      text_hi="यह बात सुनाई दी पर साफ़ दिखी नहीं। इसमें किस बात का ध्यान रखना है?"))
        if ev.speech and ev.quantity.source == "unknown" and "this much" in s.action:
            questions.append(Question(id="", evidence_id=ev.id, kind="quantity",
                                      frame_id=ev.visual.best_frame_id if ev.visual else None, clip_ms=None,
                                      text_en=f"How much is \"{ev.speech.ref_word or 'this much'}\"? A spoon, a katori, or grams?",
                                      text_hi=f"\"{ev.speech.ref_word or 'इतना'}\" यानी कितना? चम्मच, कटोरी या ग्राम में बताइए।"))


def apply_answers(evidence: list[Evidence], steps: list[Step], ingredients: list[Ingredient],
                  questions: list[Question], answers: dict[str, dict], *, duration_ms: int | None = None) -> None:
    """v2 answers: a chosen candidate frame links the step; other kinds as before."""
    rest = {}
    by_ev = {e.id: e for e in evidence}
    for q in questions:
        a = answers.get(q.id)
        if not a:
            continue
        if q.kind == "choose" or (q.kind == "cue" and a["status"] == "family_confirmed"
                                  and a.get("value") in q.review_frames):
            ev = by_ev[q.evidence_id]
            step = next(s for s in steps if s.evidence_id == ev.id)
            ev.confirmation.status, ev.confirmation.value, ev.confirmation.at = a["status"], a.get("value"), a["at"]
            pick = next((c for c in ev.candidates if c.best_frame_id == a.get("value")), None)
            if pick is not None:
                ev.visual = VisualEvidence(frame_ids=pick.frame_ids, interval_ms=pick.interval_ms,
                                           best_frame_id=pick.best_frame_id)
                step.status = "linked"
                start, end = pick.interval_ms
                # Avoid padding past a possible pour or the end of the source.
                stop = max(start + 1, end)
                step.clips.see_ms = (max(0, start - 500), min(stop, duration_ms) if duration_ms else stop)
                if ev.speech:
                    ref = ev.speech.ref_ms or ev.speech.interval_ms
                    ev.offset_ms = start - ref[0]
                step.reason = "The family chose this moment."
            elif a.get("value") in q.review_frames:
                fid = a["value"]
                ms = int(fid[1:])
                end = min(ms + 1000, duration_ms or ms + 1000, ev.boundary.ms if ev.boundary else ms + 1000)
                step.clips.see_ms = (max(0, ms - 500), end)
                ev.visual = VisualEvidence(frame_ids=[fid], best_frame_id=fid, interval_ms=(ms, ms))
                ev.offset_ms = ms - (ev.speech.ref_ms or ev.speech.interval_ms)[0] if ev.speech else None
                step.status = "linked"
                step.reason = "The family selected a frame from the original video."
            else:
                step.status = "needs_confirmation"
                step.clips.see_ms = None
                ev.visual = None
                ev.offset_ms = None
                step.reason = "The family ruled out these moments. Listen to the original instruction."
        elif q.kind == "omission":
            # The answer belongs to the question, not the unrelated step nearest in time.
            continue
        elif q.kind == "quantity" and not q.subject:
            ev = by_ev[q.evidence_id]
            ev.quantity = Quantity(text=a.get("value"), source="family", derivation="Confirmed by family")
            subject = next(s.subject for s in steps if s.evidence_id == ev.id)
            for ingredient in ingredients:
                if ingredient.name == subject and ev.id in ingredient.evidence_ids and ingredient.quantity.source == "unknown":
                    ingredient.quantity = ev.quantity
        else:
            rest[q.id] = a
    v1.apply_answers(evidence, steps, ingredients, [q for q in questions if q.kind not in ("choose", "omission")], rest)
