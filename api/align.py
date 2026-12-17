"""Deterministic temporal grounding of speech references in video.

Pure functions: no I/O, no model calls, no clock. Given timed words and per-frame observations
(made without seeing the transcript), decide which visual event a spoken reference points to,
or abstain with a reason.

Speech and action need not be simultaneous: a cook may show the pan and speak seconds later, or
speak first and act after. So the reference is never resolved to "the frame at the same time".
For "when it looks like this, add milk", the milk pour is located independently and only states
*before* the pour are eligible, however close later frames are to the words.

Score (documented heuristic, not a probability), each term in [0, 1]:
  total = 0.45·semantic + 0.25·visibility + 0.20·sequence + 0.10·proximity
Abstain when total < MIN_SCORE, or a distinct alternative is within MIN_MARGIN, or a hard
requirement (the pour, the ingredient) is not visible.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import lexicon
from .schema import FrameObs, Score, Utterance, VisualEvent, Word
from .speech import norm

WINDOW_MS = 8000
EVENT_GAP_MS = 1500
MIN_VISIBILITY = 0.3
MIN_SCORE = 0.65
MIN_MARGIN = 0.10
PRE_ANCHOR_GUARD_MS = 150
W_SEMANTIC, W_VISIBILITY, W_SEQUENCE, W_PROXIMITY = 0.45, 0.25, 0.20, 0.10


# ---------------------------------------------------------------- cues from speech


@dataclass
class Cue:
    kind: str                     # "state_before_action" | "state" | "amount" | "action"
    utterance_id: str
    word_ids: list[str]
    ref_word_id: str | None
    speech_ms: tuple[int, int]
    ingredient: str | None        # what the reference is about ("gajar aisi" -> carrot)
    action: str | None            # spoken action kind ("daalna" -> add)
    action_ingredient: str | None # object of the action ("doodh daalna" -> milk)
    quote: str
    also: tuple[str, ...] = ()    # further foods pointed at together ("ye adrak aur lahsun")


def state_i_raw(norms: list[str]) -> int | None:
    return next((i for i, n in enumerate(norms) if n in lexicon.STATE_REFS or n in lexicon.AMOUNT_REFS), None)


def _pointer(norms: list[str], ings: list[tuple[int, str]]) -> tuple[int, list[tuple[int, str]]] | None:
    """"ye/yah" directly followed (within two words) by a food, plus foods joined to it by "and"."""
    at = dict(ings)
    for d, n in enumerate(norms):
        if n not in lexicon.DEICTIC:
            continue
        first = next((j for j in (d + 1, d + 2) if j in at), None)
        if first is None:
            continue
        foods = [(first, at[first])]
        j = first + 1
        while j < len(norms) and j <= first + 4:
            if j in at:
                foods.append((j, at[j]))
            elif norms[j] not in AND_WORDS and not any(j == k for k, _ in ings):
                break
            j += 1
        return d, foods
    return None


AND_WORDS = {norm(w) for w in ("और", "व", "aur", "and", ",")}


def cues(utterances: list[Utterance], words: dict[str, Word]) -> list[Cue]:
    out: list[Cue] = []
    for u in utterances:
        toks = [words[i] for i in u.word_ids]
        norms = [norm(w.text) for w in toks]
        ings = lexicon.find_ingredients([w.text for w in toks])
        verbs = [(i, lexicon.verb_of(w.text)) for i, w in enumerate(toks)]
        # "paani ... add nahi karna": a verb negated within the next three words is an instruction
        # not to act, which has no moment to show.
        verbs = [(i, v) for i, v in verbs if v and not any(n in lexicon.NEGATIONS for n in norms[i + 1:i + 4])]
        if not verbs and any(n in lexicon.NEGATIONS for n in norms) and state_i_raw(norms) is None:
            continue
        state_i = next((i for i, n in enumerate(norms) if n in lexicon.STATE_REFS), None)
        amount_i = next((i for i, n in enumerate(norms) if n in lexicon.AMOUNT_REFS), None)

        def nearest_ing(pos: int, before_only: bool = False) -> str | None:
            cands = [(abs(i - pos), i, n) for i, n in ings if not before_only or i < pos]
            return min(cands)[2] if cands else None

        def speech_span(idx: int | None) -> tuple[int, int]:
            if idx is None:
                return (u.start_ms, u.end_ms)
            w = toks[idx]
            return (w.start_ms, w.end_ms)

        pointer = None if (state_i is not None or amount_i is not None) else _pointer(norms, ings)
        if pointer is not None:
            d_i, foods_at = pointer
            food_i, pointed = foods_at[0]
            last_i = foods_at[-1][0]
            later = [(i, v) for i, v in verbs if i > last_i]
            act_i, act = later[0] if later else (None, None)
            also = tuple(n for _, n in foods_at[1:] if n != pointed)
            if act == "add":
                # The thing added: another food named before the verb, or the pointed food itself
                # if she refers back to it ("yah mixture taiyar hai, ab ise daal")
                obj = [(act_i - i, n) for i, n in ings if last_i < i < act_i and n != pointed]
                if obj:
                    act_ing = min(obj)[1]
                elif any(n in lexicon.OBJECT_PRONOUNS for n in norms[last_i + 1:act_i]):
                    act_ing = pointed
                else:
                    act_ing = None
                out.append(Cue("state_before_action", u.id, u.word_ids, toks[d_i].id, speech_span(d_i),
                               pointed, act, act_ing, u.text, also))
            else:
                out.append(Cue("state", u.id, u.word_ids, toks[d_i].id, speech_span(d_i),
                               pointed, act, None, u.text, also))
        elif state_i is not None:
            later = [(i, v) for i, v in verbs if i > state_i]
            act_i, act = later[0] if later else (None, None)
            act_ing = None
            if act_i is not None:
                obj = [(act_i - i, n) for i, n in ings if state_i < i < act_i]
                act_ing = min(obj)[1] if obj else None
            out.append(Cue("state_before_action", u.id, u.word_ids, toks[state_i].id, speech_span(state_i),
                           nearest_ing(state_i, before_only=True), act, act_ing, u.text))
        elif amount_i is not None:
            out.append(Cue("amount", u.id, u.word_ids, toks[amount_i].id, speech_span(amount_i),
                           nearest_ing(amount_i), verbs[0][1] if verbs else None, None, u.text))
        elif verbs:
            vi, v = verbs[0]
            out.append(Cue("action", u.id, u.word_ids, None, (u.start_ms, u.end_ms),
                           nearest_ing(vi), v, nearest_ing(vi), u.text))
    return out


# ---------------------------------------------------------------- events from frames


def _state_tokens(state: str) -> set[str]:
    return {t for t in norm(state).replace(",", " ").split() if len(t) > 2}


def similar_state(a: str, b: str, threshold: float = 0.5) -> bool:
    ta, tb = _state_tokens(a), _state_tokens(b)
    if not ta and not tb:
        return True
    return len(ta & tb) / max(1, len(ta | tb)) >= threshold


def events(frames: list[FrameObs], boundaries: list[int] | None = None) -> list[VisualEvent]:
    """Merge adjacent frames with the same action, ingredient and a similar visible state into
    events. Never across an edit boundary. Order-preserving."""
    out: list[VisualEvent] = []
    cur: list[FrameObs] = []
    cuts = sorted(boundaries or [])

    def shot(ms: int) -> int:
        return sum(1 for b in cuts if b <= ms)

    def key(f: FrameObs):
        kind = lexicon.action_kind(f.action)
        ing = None
        if kind in ("pour", "add", "gesture"):
            ing = lexicon.action_ingredient(f.action)  # "pouring salt": the thing moving, not the bowl
        if ing is None:
            ing = next((n for n in (lexicon.vision_ingredient(x) for x in f.ingredients) if n), None)
        return (kind, ing, f.occluded)

    def flush():
        if not cur:
            return
        kind, ing, _ = key(cur[0])
        best = max(cur, key=lambda f: (f.visibility, -f.ms))
        out.append(VisualEvent(
            id=f"e{len(out):03d}", frame_ids=[f.id for f in cur], interval_ms=(cur[0].ms, cur[-1].ms),
            best_frame_id=best.id, ingredient=ing, action=cur[0].action,
            state=best.state, visibility=round(sum(f.visibility for f in cur) / len(cur), 3),
            kind=kind if kind in ("state", "pour", "add", "gesture", "stir") else "other"))

    for f in sorted(frames, key=lambda f: f.ms):
        if cur and (key(f) != key(cur[-1]) or f.ms - cur[-1].ms > EVENT_GAP_MS
                    or shot(f.ms) != shot(cur[-1].ms) or not similar_state(f.state, cur[-1].state)):
            flush()
            cur = []
        cur.append(f)
    flush()
    return out


# ---------------------------------------------------------------- matching


@dataclass
class Match:
    cue: Cue
    status: str                    # "linked" | "needs_confirmation"
    event: VisualEvent | None
    anchor: VisualEvent | None
    score: Score | None
    reason: str
    uncertainty: list[str] = field(default_factory=list)
    alternatives: list[tuple[str, float]] = field(default_factory=list)


def _segment_bounds(t: int, boundaries: list[int], duration_ms: int) -> tuple[int, int]:
    lo, hi = 0, duration_ms
    for b in sorted(boundaries):
        if b <= t:
            lo = b
        elif b > t:
            hi = b
            break
    return lo, hi


def window(cue: Cue, boundaries: list[int], duration_ms: int) -> tuple[int, int]:
    lo, hi = _segment_bounds(cue.speech_ms[0], boundaries, duration_ms)
    return max(lo, cue.speech_ms[0] - WINDOW_MS), min(hi, cue.speech_ms[1] + WINDOW_MS)


def anchor_window(cue: Cue, boundaries: list[int], duration_ms: int) -> tuple[int, int]:
    """Where the action after a state may be: the cue's shot plus the next one. Videos often cut
    from the ready bowl or pan straight to the pour, so the pour sits just after an edit."""
    lo, hi = window(cue, boundaries, duration_ms)
    nxt = [b for b in sorted(boundaries) if b > hi]
    return lo, min(cue.speech_ms[1] + WINDOW_MS, nxt[0] if nxt else duration_ms)


def _in(ev: VisualEvent, win: tuple[int, int]) -> bool:
    """Overlaps the search window. Shots are already split at edit boundaries."""
    return ev.interval_ms[1] >= win[0] and ev.interval_ms[0] <= win[1]


def _known(text: str | None) -> bool:
    return bool(text) and text.strip().casefold() not in ("unknown", "none", "n/a", "")


def _proximity(gap_ms: int) -> float:
    return max(0.0, 1.0 - abs(gap_ms) / WINDOW_MS)


def _score(semantic: float, visibility: float, sequence: float, proximity: float) -> float:
    return round(W_SEMANTIC * semantic + W_VISIBILITY * visibility + W_SEQUENCE * sequence
                 + W_PROXIMITY * proximity, 4)


def _decide(cue: Cue, scored: list[tuple[float, Score, VisualEvent]], anchor: VisualEvent | None,
            evs: list[VisualEvent]) -> Match:
    if not scored:
        return Match(cue, "needs_confirmation", None, anchor, None,
                     "No clear view of it near her words.", ["no_visible_candidate"])
    scored.sort(key=lambda x: -x[0])
    top_total, top_score, top = scored[0]
    # A distinct alternative is a candidate that is not the next/previous event of the same kind
    # and ingredient as the top (those are the same moment split by sampling).
    order = {e.id: i for i, e in enumerate(evs)}

    def same_moment(a: VisualEvent, b: VisualEvent) -> bool:
        """Neighbouring events, or the same kind of action on the same food under a second apart
        (one pour split by a frame the model described differently)."""
        if abs(order[a.id] - order[b.id]) <= 1 and a.ingredient == b.ingredient and (
                a.state == b.state or similar_state(a.state, b.state)):
            return True
        gap = max(a.interval_ms[0], b.interval_ms[0]) - min(a.interval_ms[1], b.interval_ms[1])
        return a.kind == b.kind and a.kind != "state" and a.ingredient == b.ingredient and gap <= 1000

    distinct = [(t, e) for t, _, e in scored[1:] if not same_moment(top, e)]
    margin = round(top_total - distinct[0][0], 4) if distinct else 1.0
    score = top_score.model_copy(update={"margin": margin})
    alts = [(e.id, t) for t, e in distinct[:3]]
    if top_total < MIN_SCORE:
        return Match(cue, "needs_confirmation", top, anchor, score,
                     f"Best match scored {top_total:.2f}, below {MIN_SCORE}.", ["low_score"], alts)
    if margin < MIN_MARGIN:
        return Match(cue, "needs_confirmation", top, anchor, score,
                     f"Two different moments look equally likely (margin {margin:.2f}).", ["ambiguous"], alts)
    return Match(cue, "linked", top, anchor, score, "", [], alts)


def match_state_before_action(cue: Cue, evs: list[VisualEvent], boundaries: list[int],
                              duration_ms: int) -> Match:
    win = window(cue, boundaries, duration_ms)
    awin = anchor_window(cue, boundaries, duration_ms)
    want_anchor = {"add": ("pour", "add")}.get(cue.action or "", ("pour", "add"))
    anchors = [e for e in evs if _in(e, awin) and e.kind in want_anchor
               and (cue.action_ingredient is None or lexicon.compatible(e.ingredient, cue.action_ingredient))]
    if not anchors:
        what = cue.action_ingredient or "the next ingredient"
        return Match(cue, "needs_confirmation", None, None, None,
                     f"We can't see {what} going in, so we can't tell which moment was just before it.",
                     ["anchor_not_visible"])
    # The anchor is the action the words describe: nearest onset to the words, either side.
    anchor = min(anchors, key=lambda e: abs(e.interval_ms[0] - cue.speech_ms[0]))
    onset = anchor.interval_ms[0]
    scored = []
    for e in evs:
        if not _in(e, win) or e is anchor:
            continue
        if e.interval_ms[0] >= onset:                     # hard: at or after the pour
            continue
        if e.kind in ("pour", "add", "gesture"):          # hard: not a state of the pan
            continue
        if e.visibility < MIN_VISIBILITY:                 # hard: can't see it
            continue
        if cue.ingredient and e.ingredient and not lexicon.compatible(e.ingredient, cue.ingredient):
            continue                                      # hard: a different ingredient
        semantic = (0.6 if e.ingredient == cue.ingredient and cue.ingredient else 0.2 if e.ingredient is None else 0.0)
        semantic += 0.4 if _known(e.state) else 0.0
        # "Jab aisi ho jaaye" names the state reached just before the action. A state the
        # ingredient later changed out of (before the pour), or one followed by another
        # addition, is superseded.
        later = [x for x in evs if e.interval_ms[1] < x.interval_ms[0] < onset]
        added = any(x.kind in ("pour", "add") for x in later)
        changed = any(x.kind in ("state", "stir") and x.ingredient == e.ingredient
                      and x.visibility >= MIN_VISIBILITY and not similar_state(x.state, e.state) for x in later)
        sequence = 0.3 if (added or changed) else 1.0
        gap = onset - e.interval_ms[1]
        parts = Score(total=0, semantic=semantic, visibility=e.visibility, sequence=sequence,
                      proximity=_proximity(gap), margin=0)
        total = _score(semantic, e.visibility, sequence, parts.proximity)
        scored.append((total, parts.model_copy(update={"total": total}), e))
    m = _decide(cue, scored, anchor, evs)
    if m.event is not None and m.status == "linked":
        names = {"carrot": "carrots", "nuts": "nuts"}
        m.reason = (f"Last clear view of the {names.get(cue.ingredient or '', cue.ingredient or 'pan')} before the "
                    f"{cue.action_ingredient or 'next ingredient'} went in at {onset / 1000:.1f} s. "
                    f"Frames from the pour onward were excluded, even though they were closer to her words.")
    return m


def match_state(cue: Cue, evs: list[VisualEvent], boundaries: list[int], duration_ms: int) -> Match:
    """"ye adrak aur lahsun": the named food as it looks when she points at it.

    The food must be seen (a named or plausibly read label); nearer the pointing word is better.
    Several views of the same food in a row are one moment, so only a different food can make
    the choice ambiguous.
    """
    win = window(cue, boundaries, duration_ms)
    wanted = [f for f in (cue.ingredient, *cue.also) if f]
    best: dict[str, tuple[float, Score, VisualEvent]] = {}
    for e in evs:
        if not _in(e, win) or e.visibility < MIN_VISIBILITY or e.ingredient is None:
            continue
        if not any(lexicon.compatible(e.ingredient, f) for f in wanted):
            continue
        exact = e.ingredient in wanted
        semantic = (1.0 if exact else 0.8) * (1.0 if e.kind in ("state", "stir") else 0.8)
        centre = (e.interval_ms[0] + e.interval_ms[1]) // 2
        parts = Score(total=0, semantic=semantic, visibility=e.visibility, sequence=1.0,
                      proximity=_proximity(centre - cue.speech_ms[0]), margin=0)
        total = _score(semantic, e.visibility, 1.0, parts.proximity)
        if e.ingredient not in best or total > best[e.ingredient][0]:
            best[e.ingredient] = (total, parts.model_copy(update={"total": total}), e)
    m = _decide(cue, list(best.values()), None, evs)
    if m.event is not None and m.status == "linked":
        m.reason = (f"The {m.event.ingredient} as seen at {m.event.interval_ms[0] / 1000:.1f}s, "
                    f"when she said \"{cue.quote}\".")
    return m


def match_amount(cue: Cue, evs: list[VisualEvent], boundaries: list[int], duration_ms: int) -> Match:
    win = window(cue, boundaries, duration_ms)
    scored = []
    for e in evs:
        if not _in(e, win) or e.visibility < MIN_VISIBILITY:
            continue
        if cue.ingredient and e.ingredient and not lexicon.compatible(e.ingredient, cue.ingredient):
            continue
        kind_w = {"gesture": 1.0, "add": 0.7, "pour": 0.7}.get(e.kind, 0.2)
        ing_w = 1.0 if (cue.ingredient and e.ingredient == cue.ingredient) else 0.8 if (cue.ingredient and lexicon.compatible(e.ingredient, cue.ingredient) and e.ingredient) else 0.5 if e.ingredient is None else 0.0
        semantic = round(0.6 * kind_w + 0.4 * ing_w, 4)
        centre = (e.interval_ms[0] + e.interval_ms[1]) // 2
        gap = centre - (cue.speech_ms[0] + cue.speech_ms[1]) // 2
        parts = Score(total=0, semantic=semantic, visibility=e.visibility, sequence=1.0,
                      proximity=_proximity(gap), margin=0)
        total = _score(semantic, e.visibility, 1.0, parts.proximity)
        scored.append((total, parts.model_copy(update={"total": total}), e))
    m = _decide(cue, scored, None, evs)
    if m.event is not None and m.status == "linked":
        m.reason = (f"{m.event.kind.capitalize()} with the {m.event.ingredient or 'ingredient'} at "
                    f"{m.event.interval_ms[0] / 1000:.1f}s, nearest to \"{cue.quote}\".")
    return m


def match_action(cue: Cue, evs: list[VisualEvent], boundaries: list[int], duration_ms: int) -> Match:
    win = window(cue, boundaries, duration_ms)
    kinds = {"add": ("add", "pour"), "roast": ("stir", "state"), "fry": ("stir", "state", "add"), "stir": ("stir",),
             "cook": ("state", "stir")}.get(cue.action or "", ())
    if not cue.action_ingredient:
        kinds = ()  # "add it now": with no named food there is nothing specific to look for
    scored = []
    for e in evs:
        if not _in(e, win) or e.kind not in kinds or e.visibility < MIN_VISIBILITY:
            continue
        if cue.action_ingredient and e.ingredient and not lexicon.compatible(e.ingredient, cue.action_ingredient):
            continue
        semantic = 0.5 + (0.5 if cue.action_ingredient and e.ingredient and lexicon.compatible(e.ingredient, cue.action_ingredient) else 0.0)
        gap = e.interval_ms[0] - cue.speech_ms[0]
        parts = Score(total=0, semantic=semantic, visibility=e.visibility, sequence=1.0, proximity=_proximity(gap), margin=0)
        total = _score(semantic, e.visibility, 1.0, parts.proximity)
        scored.append((total, parts.model_copy(update={"total": total}), e))
    m = _decide(cue, scored, None, evs)
    if m.event is None:
        m.status, m.reason = "speech_only", "Said, but not clearly seen."
    elif m.status == "linked":
        m.reason = f"Seen at {m.event.interval_ms[0] / 1000:.1f}s."
    return m


def _same_moment(a: VisualEvent, b: VisualEvent) -> bool:
    """One physical action, possibly split into several events by differently described frames."""
    if a.id == b.id:
        return True
    gap = max(a.interval_ms[0], b.interval_ms[0]) - min(a.interval_ms[1], b.interval_ms[1])
    return a.kind == b.kind and a.kind != "state" and a.ingredient == b.ingredient and gap <= 1000


def _food(c: Cue) -> str | None:
    return c.action_ingredient if c.kind == "state_before_action" else c.ingredient


def _repeat(a: Cue, b: Cue) -> bool:
    """The same instruction said twice ("add a little more maida" ... "I added a little more maida"):
    both may point at the one moment."""
    fa, fb = _food(a), _food(b)
    return (fa is not None and fb is not None and lexicon.compatible(fa, fb)
            and abs(a.speech_ms[0] - b.speech_ms[0]) <= REPEAT_WITHIN_MS)


REPEAT_WITHIN_MS = 10_000


def _closeness(m: Match) -> int:
    return abs(m.event.interval_ms[0] - m.cue.speech_ms[0]) if m.event else 1 << 30


def ground(utterances: list[Utterance], words: list[Word], frames: list[FrameObs],
           duration_ms: int, boundaries: list[int] | None = None) -> tuple[list[Match], list[VisualEvent]]:
    """Match every cue, then make links exclusive: one visual moment grounds one instruction,
    unless the two are a repeat of the same instruction about the same food.

    When two other cues link the same moment, the better fit keeps it (higher score, then nearer in
    time to its pointing word); the other is matched again without that moment and abstains if
    nothing else fits.
    """
    by_id = {w.id: w for w in words}
    evs = events(frames, boundaries)
    fns = {"state_before_action": match_state_before_action, "state": match_state, "amount": match_amount,
           "action": match_action}
    cs = cues(utterances, by_id)
    excluded: list[set[str]] = [set() for _ in cs]

    def run(i: int) -> Match:
        pool = [e for e in evs if e.id not in excluded[i]]
        m = fns[cs[i].kind](cs[i], pool, boundaries or [], duration_ms)
        if excluded[i] and m.status != "linked" and m.event is None:
            m.uncertainty.append("moment_taken_by_another_step")
        return m

    out = [run(i) for i in range(len(cs))]
    for _ in range(len(cs)):
        linked = [i for i, m in enumerate(out) if m.status == "linked" and m.event is not None]
        clash = next(((i, j) for a, i in enumerate(linked) for j in linked[a + 1:]
                      if _same_moment(out[i].event, out[j].event) and not _repeat(out[i].cue, out[j].cue)), None)
        if clash is None:
            break
        i, j = clash
        key = lambda k: (-(out[k].score.total if out[k].score else 0), _closeness(out[k]))  # noqa: E731
        loser = max((i, j), key=key)
        winner = j if loser == i else i
        excluded[loser] |= {e.id for e in evs if _same_moment(e, out[winner].event)}
        out[loser] = run(loser)
        if out[loser].status != "linked" and not out[loser].reason.startswith("Another"):
            out[loser].reason = "Another instruction is a better fit for the only matching moment. " + out[loser].reason
    return out, evs


# ---------------------------------------------------------------- playback intervals


def see_clip(m: Match, duration_ms: int, min_ms: int = 3000, max_ms: int = 6000) -> tuple[int, int] | None:
    """A 3–6 s loop ending just before the anchor (so the milk never covers the cue)."""
    if m.event is None:
        return None
    s, e = m.event.interval_ms
    end = e + 500
    if m.anchor is not None:
        end = min(end, m.anchor.interval_ms[0] - PRE_ANCHOR_GUARD_MS)
    end = max(0, min(end, duration_ms))
    start = max(0, end - max_ms, min(s, end - min_ms))
    if m.anchor is None and end - start < min_ms:
        end = min(duration_ms, start + min_ms)
    return (start, end) if end > start else None


def hear_clip(m: Match, utterance: Utterance, duration_ms: int) -> tuple[int, int]:
    return (max(0, utterance.start_ms - 200), min(duration_ms, utterance.end_ms + 300))
