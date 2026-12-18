"""Engine v2 orchestration: instructions -> multi-signal grounding -> composition -> verification.

`run` is pure apart from the optional verifier, so the same code scores fixtures offline (no
verifier) and real jobs (with one).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from . import compose2, ground2, instructions, lexicon, lexicon2
from .schema import (Evidence, FoodName, FrameObs, Ingredient, Question, Step, Utterance, Verification,
                     VisualEvidence, Word)

VERSION = "2.0.1"

# verifier(evidence, instruction_en, candidate intervals) -> Verification
Verifier = Callable[[Evidence, str, list[tuple[int, int]]], Verification]


def run(utts: list[Utterance], words: list[Word], frames: list[FrameObs], duration_ms: int,
        names: list[FoodName] | None = None, meanings: dict[str, str] | None = None,
        verifier: Verifier | None = None, max_verify: int = 8,
        ) -> tuple[list[Step], list[Evidence], list[Ingredient], list[Question]]:
    with lexicon.using(list(names or []) + lexicon2.base_names()):
        instrs = instructions.extract(utts, words)
        results = ground2.ground(instrs, frames)
        steps, evidence, ingredients, questions = compose2.compose(
            instrs, results, utts, words, frames, duration_ms, meanings=meanings)
    if verifier is None:
        return steps, evidence, ingredients, questions
    done = 0
    by_ev = {e.id: (e, r) for e, r in zip(evidence, results)}
    for ev in evidence:
        _, res = by_ev[ev.id]
        if ev.level == "verified" or not res.moments or done >= max_verify:
            continue
        if any(c.kind != "omission" for c in ev.conflicts):
            continue
        meaning = ev.speech.meaning if ev.speech and ev.speech.meaning else (ev.speech.quote if ev.speech else "")
        step = next(s for s in steps if s.evidence_id == ev.id)
        ver = verifier(ev, f"{step.action}. She said: {meaning}", [m.interval for m in res.moments])
        done += 1
        ev.verification = ver
        # the second look may pick a moment, never a food: an ingredient claim still needs the food
        # supported by the independent observations of the chosen moment
        if ver.choice is not None and ver.choice < len(res.moments) \
                and res.moments[ver.choice].best.total >= ground2.SUGGEST_MIN \
                and ground2.food_supports(res.ins, res.moments[ver.choice].best):
            m = res.moments[ver.choice]
            c = ground2.to_candidate(m)
            ev.level = "verified"
            ev.visual = VisualEvidence(frame_ids=c.frame_ids, interval_ms=c.interval_ms, best_frame_id=c.best_frame_id,
                                       cue=m.best.event.state or None)
            ev.offset_ms = c.interval_ms[0] - res.ins.ref_ms
            ev.uncertainty = ["verified_by_second_look"]
            step.status = "linked"
            step.clips.see_ms = compose2._see(c.interval_ms, res.anchor, duration_ms)
            step.reason = f"Confirmed by a second look at {c.interval_ms[0] / 1000:.1f} s: {ver.reason}"
        elif ver.choice is not None:
            step.reason += f" A second look preferred moment {ver.choice + 1}, but the food there is not identified, so it stays a suggestion."
        else:
            ev.level = "unresolved"  # candidates are kept for the record; the UI shows them only for suggested steps
            step.status = "needs_confirmation"
            step.reason = f"A second look found none of the candidate moments convincing. {ver.reason}".strip()
    compose2.refresh_questions(steps, evidence, questions)
    for k, q in enumerate(questions):
        q.id = f"q{k:02d}"
    return steps, evidence, ingredients, questions


def bedrock_verifier(video: Path, fdir: Path, duration_ms: int, ledger) -> Verifier:
    from . import verify  # noqa: PLC0415

    call = verify._bedrock_caller(ledger)

    def v(ev: Evidence, instruction_en: str, intervals: list[tuple[int, int]]) -> Verification:
        frames = [verify.resample(video, fdir, iv, duration_ms) for iv in intervals[:3]]
        return verify.verify(instruction_en, ev.speech.quote if ev.speech else "", frames, call)
    return v
