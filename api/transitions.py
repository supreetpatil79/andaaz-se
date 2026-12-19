"""Ground conditional instructions against a visible ingredient addition (pipeline 2.2).

Observation timestamps are sampled, so "boundary" means the first observed frame
of the addition. No attempt is made to estimate sub-frame precision.
"""
from __future__ import annotations

from . import compose2, ground2 as g, instructions, lexicon, lexicon2
from .schema import Boundary, FoodName, FrameObs, Utterance, Word

VERSION = "2.3.0"
MIN_VISIBILITY = 0.60
MAX_GAP_MS = 1500
LOOKBACK_MS = 3000


def clear(f: FrameObs) -> bool:
    return not f.occluded and f.visibility >= MIN_VISIBILITY


def _before(ins: instructions.Instruction, events: list[g.Event], frames: list[FrameObs]) -> g.Result:
    """Search the action first, then walk back from its start, never from the speech."""
    result = g.Result(ins, "unresolved", reason="We couldn't locate the addition clearly enough to show the step before it.")
    actions = [e for e in events if e.action in ("add", "pour")
               and e.interval[1] >= ins.ref_ms - 10_000 and e.interval[0] <= ins.ref_ms + 20_000
               and any(clear(f) for f in e.frames)]
    # Do not treat two different liquids as interchangeable even if v2's soft matcher would.
    exact = [e for e in actions if ins.anchor_entity and e.certain and e.food == ins.anchor_entity]
    plausible = [e for e in actions if not ins.anchor_entity or not e.certain or e.food == ins.anchor_entity]
    if not plausible:
        return result
    if len(plausible) > 1:
        result.reason = "Several additions could fit her words. Ask which one she meant."
        return result
    anchor = result.anchor = plausible[0]
    start = anchor.interval[0]
    # Stop at a cut, a hidden view, an intervening addition, or a break in sampling.
    # A cut directly at the addition is allowed for review but not for auto-linking.
    run: list[FrameObs] = []
    for f in reversed(frames):
        if f.ms >= start:
            continue
        if (start - f.ms > LOOKBACK_MS or (run[-1].ms if run else start) - f.ms > MAX_GAP_MS
                or not clear(f) or (run and f.shot != run[-1].shot)
                or lexicon2.frame_action(f.action) in g.ADDING):
            break
        run.append(f)
    if not run or abs((run[0].shot or 0) - anchor.shot) > 1:
        result.reason = "The view just before the addition is hidden or missing."
        return result
    # Use the most recent uninterrupted event. The earlier state can have the very
    # same ingredient and action as the final one, so read the cue from the last frame.
    state = g.events(list(reversed(run)))[-1]
    last = state.frames[-1]
    state.best_frame_id = last.id
    state.state = " ".join(x for x in (last.state, last.transition) if x and x.lower() != "unknown")
    score = g.score(ins, state, anchor.shot, None, "before_addition", 1)
    if score.excluded or score.channels["ingredient"].penalty:
        result.reason = "The visible food before the addition does not match the instruction."
        return result
    result.moments = [g.Moment(score, [state])]
    # A strong temporal relationship is direct evidence for a conditional cue.
    # A generic similarity score alone cannot verify it. Keep that score unchanged for audit.
    def shows_subject(f: FrameObs) -> bool:
        return bool(ins.entity) and any(lexicon2.certain_label(label) == ins.entity for label in f.ingredients)

    before_support = sum(shows_subject(f) and not f.ambiguity for f in state.frames)
    after_support = sum(clear(f) and not f.ambiguity and lexicon2.certain_label(g._moving(f.action)) == ins.anchor_entity
                        for f in anchor.frames)
    visible_state = bool(state.state) and not last.ambiguity and not last.occluded
    state_ok = not ins.states or lexicon2.state_match(ins.states, state.state) == 1.0
    supported = (bool(exact) and clear(anchor.frames[0]) and state.shot == anchor.shot
                 and before_support >= 2 and shows_subject(last) and after_support >= 2
                 and visible_state and state_ok
                 and not anchor.frames[0].ambiguity
                 and lexicon2.certain_label(g._moving(anchor.frames[0].action)) == ins.anchor_entity)
    result.level = "verified" if supported else "suggested"
    if supported:
        result.reason = (f"Last clear view of {ins.entity} at {last.ms / 1000:.1f} s. "
                         f"The {ins.anchor_entity} addition is first visible at {start / 1000:.1f} s.")
    else:
        result.reason = "Possible view before the addition. Check the frame with the cook."
    return result


def _fallback(res: g.Result, frames: list[FrameObs]) -> g.Result:
    """"Ye X ... ab daalo" points at a visible thing, not at a look that must hold until the addition.
    When the addition path shows nothing for such a cue, offer the general matcher's moments for the
    family to choose. A state cue ("aisi") keeps showing nothing: only the view before the addition
    answers it. Searched alone so it cannot bias the order of other steps, and never verified."""
    if res.moments or res.ins.pointer != "deictic":
        return res
    alt = g.ground([res.ins], frames)[0]
    if not alt.moments:
        return res
    alt.level = "suggested"
    alt.anchor = None
    alt.reason = f"{res.reason} Possible moments are shown for the family to confirm."
    return alt


def run(utts: list[Utterance], words: list[Word], frames: list[FrameObs], duration_ms: int,
        names: list[FoodName] | None = None, meanings: dict[str, str] | None = None):
    by_time = {f.ms: f for f in frames if 0 <= f.ms < duration_ms}
    ordered = [by_time[ms] for ms in sorted(by_time)]
    with lexicon.using(list(names or []) + lexicon2.base_names()):
        instrs = instructions.extract(utts, words, guard_negation=True, skip_intro=True)
        events = g.events(ordered)
        # Only ordinary steps use the old search. A discarded conditional result must
        # never bias the next instruction's sequence score.
        ordinary = iter(g.ground([i for i in instrs if not i.anchor_action and not i.negated], ordered))
        results = []
        for i in instrs:
            if i.negated:
                results.append(g.Result(i, "unresolved", reason="This may be a warning or a condition. Listen before continuing."))
            else:
                results.append(_fallback(_before(i, events, ordered), ordered) if i.anchor_action else next(ordinary))
        steps, evidence, ingredients, questions = compose2.compose(
            instrs, results, utts, words, ordered, duration_ms, meanings=meanings)
    by_step = {s.evidence_id: s for s in steps}
    conditional_ids = set()
    for ev, res in zip(evidence, results, strict=True):
        if res.ins.anchor_action or res.ins.negated:
            conditional_ids.add(ev.id)
        if res.anchor:
            first = res.anchor.frames[0]
            ev.boundary = Boundary(frame_id=first.id, ms=first.ms, action=first.action)
            if ev.visual:
                by_step[ev.id].clips.see_ms = (ev.visual.interval_ms[0], first.ms)
    by_ev = {e.id: e for e in evidence}
    for q in questions:
        if q.kind not in ("choose", "cue"):
            continue
        # For a missing state boundary a human may still supply a text answer.
        ev = by_ev[q.evidence_id]
        boundary = ev.boundary
        if not boundary and ev.id in conditional_ids:
            continue
        q.review_frames = [f.id for f in ordered if not boundary or f.ms < boundary.ms]
    return steps, evidence, ingredients, questions
