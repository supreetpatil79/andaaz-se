"""Engine v2: action-first, multi-signal temporal grounding.

For each spoken instruction, candidate moments are scored on independent channels (action, food,
state, time, order, place, shot continuity, visibility). A channel with no evidence is left out
(it lowers coverage, never the score); explicitly conflicting evidence is a penalty. The search
starts narrow and widens only when nothing is clearly right, and crosses camera cuts only with
action or state evidence, never because the same food appears somewhere else.

Output per instruction is one of three levels:
  verified   - strong, unambiguous evidence; linked automatically
  suggested  - up to three ranked candidates for the family to confirm
  unresolved - nothing defensible; ask (Puchho Dadi Se)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import lexicon, lexicon2
from .instructions import Instruction
from .schema import Candidate, Channel, FrameObs

WEIGHTS = {"action": 0.30, "ingredient": 0.20, "state": 0.15, "temporal": 0.15,
           "sequence": 0.05, "place": 0.05, "continuity": 0.05, "visibility": 0.05}
VERIFY_MIN = 0.70        # total needed to link automatically
MARGIN_MIN = 0.08        # over the best distinct alternative
CONTENT_MIN = 0.70       # at least one of action / food / state must positively match
SUGGEST_MIN = 0.40       # below this a candidate is not worth showing
KEEP_MIN = 0.25          # kept (not shown) for the verifier and for candidate-recovery metrics
CERTAIN_CONFLICT_PENALTY = 0.25
SIGMA_AFTER_MS = 12_000  # narration often precedes the action by ~10 s
SIGMA_BEFORE_MS = 5_000  # and sometimes describes what was just shown
# (name, ms before the words, ms after, furthest shot allowed; None = any, with gating)
SEARCH = [("narrow", 3_000, 5_000, 0), ("expanded", 6_000, 12_000, 1), ("wide", 10_000, 20_000, None)]
SAME_MOMENT_GAP_MS = 1_500


# ---------------------------------------------------------------- visual events


@dataclass
class Event:
    id: str
    frames: list[FrameObs]
    interval: tuple[int, int]
    shot: int
    action: str | None          # frame action kind (lexicon2.frame_action)
    modifier: str | None
    food: str | None            # canonical food, "other:..." or None
    certain: bool               # the food was named outright, not read from a description
    foods: set[str]             # every food named outright anywhere in the event's frames
    place: str | None
    state: str
    visibility: float
    best_frame_id: str


ADDING = ("add", "pour", "garnish")


def _frame_food(f: FrameObs, kind: str | None) -> tuple[str | None, bool]:
    if kind in ADDING:
        # what is being added is what the action names ("pouring milk"), never what is already in
        # the pan; an addition whose action names nothing has an unknown food
        name = lexicon2.food_of_label(_moving(f.action))
        return name, name is not None and lexicon2.certain_label(_moving(f.action)) is not None
    labels = list(f.ingredients)
    if f.object:
        labels.append(f.object)
    for lab in labels:
        name = lexicon2.food_of_label(lab)
        if name is not None and not name.startswith("other:"):
            return name, lexicon2.certain_label(lab) is not None
    for lab in labels:
        name = lexicon2.food_of_label(lab)
        if name is not None:
            return name, False
    return None, False


_VERB_WORDS = ("pouring", "adding", "sprinkling", "dropping", "putting", "tipping", "spooning", "sliding",
               "placing", "tossing in", "garnishing with", "from a spoon", "from a bowl", "into the pan", "in")


def _moving(action: str | None) -> str:
    t = f" {(action or '').lower()} "
    for w in _VERB_WORDS:
        t = t.replace(f" {w} ", " ")
    return t.strip()


def named_in(ev: "Event", food: str) -> int:
    """How many of the event's frames name this food outright (in the action for additions)."""
    n = 0
    for f in ev.frames:
        labels = [_moving(f.action)] if ev.action in ADDING else list(f.ingredients)
        n += any(lexicon2.certain_label(lab) == food for lab in labels)
    return n


def events(frames: list[FrameObs]) -> list[Event]:
    out: list[Event] = []
    cur: list[FrameObs] = []
    cur_key = None

    def flush():
        if not cur:
            return
        kind = lexicon2.frame_action(cur[0].action)
        food, certain = _frame_food(max(cur, key=lambda f: f.visibility), kind)
        best = max(cur, key=lambda f: (f.visibility * (0.5 if f.occluded else 1.0), -abs(f.ms - cur[len(cur) // 2].ms)))
        mods = [lexicon2.vision_modifier(f.action_modifier or f.action) for f in cur]
        out.append(Event(
            id=f"e{len(out):03d}", frames=list(cur), interval=(cur[0].ms, cur[-1].ms), shot=cur[0].shot or 0,
            action=kind, modifier=next((m for m in mods if m), None), food=food, certain=certain,
            foods={n for f in cur for lab in f.ingredients if (n := lexicon2.certain_label(lab))},
            place=next((p for f in cur if (p := lexicon2.vision_place(f.container) or lexicon2.vision_place(f.utensil))), None),
            state=" ".join(x for x in (cur[0].state, cur[0].transition or "") if x and x != "unknown"),
            visibility=sum(f.visibility * (0.5 if f.occluded else 1.0) for f in cur) / len(cur),
            best_frame_id=best.id))

    for f in sorted(frames, key=lambda f: f.ms):
        kind = lexicon2.frame_action(f.action)
        food, _ = _frame_food(f, kind)
        key = (f.shot or 0, kind, food, f.occluded)
        if cur and (key != cur_key or f.ms - cur[-1].ms > 2_000):
            flush()
            cur = []
        cur.append(f)
        cur_key = key
    flush()
    return out


# ---------------------------------------------------------------- scoring


@dataclass
class Scored:
    event: Event
    channels: dict[str, Channel]
    support: float
    coverage: float
    total: float
    stage: str
    excluded: str | None = None


def _ch(name: str, value: float | None, note: str = "", penalty: float = 0.0) -> Channel:
    return Channel(name=name, weight=WEIGHTS[name], value=None if value is None else round(value, 3),
                   penalty=round(penalty, 3), note=note)


def _signed_gap(ev: Event, ref_ms: int) -> int:
    lo, hi = ev.interval
    if lo <= ref_ms <= hi:
        return 0
    return lo - ref_ms if lo > ref_ms else hi - ref_ms


def score(ins: Instruction, ev: Event, ref_shot: int, prev_start: int | None, stage: str,
          shot_limit: int | None) -> Scored:
    ch: dict[str, Channel] = {}
    excluded = None
    state_step = ins.action is None and ins.pointer in ("state", "deictic") or bool(ins.anchor_action)

    # Action
    if ins.action:
        if ev.action is None:
            ch["action"] = _ch("action", None, "action not visible")
        elif ev.action == "idle":
            ch["action"] = _ch("action", 0.1, "no action under way")
        elif ev.action == "show" and ins.pointer:
            ch["action"] = _ch("action", 0.6, "something is being shown")
        else:
            v = lexicon2.action_similarity(ins.action, ev.action)
            note = f"said {ins.action}, seen {ev.action}"
            if ins.modifiers and ev.modifier:
                if ev.modifier in ins.modifiers:
                    v, note = min(1.0, v + 0.15), note + f", {ev.modifier} as said"
                else:
                    v, note = v * 0.7, note + f", {ev.modifier} not {'/'.join(ins.modifiers)}"
            ch["action"] = _ch("action", v, note)
    elif state_step:
        if ev.action in ("add", "pour", "garnish"):
            excluded = "an addition is not a state"
        ch["action"] = _ch("action", None, "step is about a state, not an action")
    else:
        ch["action"] = _ch("action", None)

    # Food identity
    pen = 0.0
    if ins.entity is None:
        ch["ingredient"] = _ch("ingredient", None, "no food named")
    elif not (ins.action in ADDING and ev.action in ADDING) and any(lexicon2.compatible(ins.entity, x) for x in ev.foods):
        exact = ins.entity in ev.foods
        ch["ingredient"] = _ch("ingredient", 1.0 if exact else 0.85, f"{ins.entity if exact else 'similar food'} named on screen")
    elif ev.food is None or ev.food.startswith("other:"):
        ch["ingredient"] = _ch("ingredient", None, "food not identified on screen")
    elif lexicon2.compatible(ins.entity, ev.food):
        exact = ev.food == ins.entity
        v = 1.0 if (ev.certain and exact) else 0.85 if ev.certain else 0.7
        ch["ingredient"] = _ch("ingredient", v, f"{ev.food} {'named' if ev.certain else 'read from its look'}")
    elif ev.certain:
        pen = CERTAIN_CONFLICT_PENALTY
        ch["ingredient"] = _ch("ingredient", 0.0, f"clearly {ev.food}, not {ins.entity}", pen)
        if ins.claim == "ingredient":
            excluded = f"this step is about {ins.entity}; the frame clearly shows {ev.food}"
    else:
        ch["ingredient"] = _ch("ingredient", 0.2, f"looks like {ev.food}, not clearly {ins.entity}")

    # State
    sm = lexicon2.state_match(ins.states, ev.state)
    ch["state"] = _ch("state", sm, ev.state[:60] if sm is not None else "")

    # Time: narration may lead the action (σ 12 s) or follow it (σ 5 s)
    d = _signed_gap(ev, ins.ref_ms)
    sigma = SIGMA_AFTER_MS if d >= 0 else SIGMA_BEFORE_MS
    ch["temporal"] = _ch("temporal", math.exp(-((d / sigma) ** 2)),
                         f"{abs(d) / 1000:.1f} s {'after' if d >= 0 else 'before'} her words")

    # Order relative to the previous linked step
    if prev_start is None:
        ch["sequence"] = _ch("sequence", None)
    else:
        ok = ev.interval[0] >= prev_start - 1_000
        ch["sequence"] = _ch("sequence", 1.0 if ok else 0.3, "in order" if ok else "before the previous step")

    # Place
    if ins.places and ev.place:
        ch["place"] = _ch("place", 1.0 if ev.place in ins.places else 0.3, ev.place)
    else:
        ch["place"] = _ch("place", None)

    # Shot continuity: crossing a cut needs action or state evidence, not just the same food
    dist = abs(ev.shot - ref_shot)
    a = ch["action"].value or 0.0
    s = ch["state"].value or 0.0
    if dist == 0:
        ch["continuity"] = _ch("continuity", 1.0, "same shot")
    elif shot_limit is not None and dist > shot_limit:
        excluded = excluded or "outside this search's shots"
        ch["continuity"] = _ch("continuity", 0.0)
    elif dist == 1:
        good = a >= 0.6 or s >= 1.0 or (state_step and ch["ingredient"].value is not None and ch["ingredient"].value >= 0.7)
        ch["continuity"] = _ch("continuity", 0.8 if good else 0.4, "next shot" + ("" if good else ", weak link"))
    else:
        if a >= 0.8 and pen == 0.0:
            ch["continuity"] = _ch("continuity", 0.6, f"{dist} shots away, same action")
        else:
            excluded = excluded or "a distant shot without the same action"
            ch["continuity"] = _ch("continuity", 0.0)

    ch["visibility"] = _ch("visibility", ev.visibility)

    avail = [c for c in ch.values() if c.value is not None]
    wsum = sum(c.weight for c in avail)
    support = sum(c.weight * c.value for c in avail) / wsum if wsum else 0.0
    coverage = wsum / sum(WEIGHTS.values())
    total = support * (0.6 + 0.4 * coverage) - sum(c.penalty for c in ch.values())
    return Scored(ev, ch, round(support, 4), round(coverage, 4), round(total, 4), stage, excluded)


def _content(sc: Scored) -> float:
    return max((sc.channels[k].value or 0.0) for k in ("action", "ingredient", "state"))


def _same_moment(a: Event, b: Event) -> bool:
    if a.shot != b.shot:
        return False
    gap = max(a.interval[0], b.interval[0]) - min(a.interval[1], b.interval[1])
    if gap > SAME_MOMENT_GAP_MS:
        return False
    foods_ok = a.food is None or b.food is None or lexicon2.compatible(a.food, b.food) or \
        a.food.startswith("other:") or b.food.startswith("other:")
    acts_ok = a.action == b.action or (a.action and b.action and lexicon2.action_similarity(a.action, b.action) >= 0.6)
    # a pause between two actions on the same food joins them only when the food is seen throughout
    pause_ok = {a.action, b.action} <= {"idle", "stir", "show"} and bool(a.foods & b.foods)
    return bool(foods_ok and (acts_ok or pause_ok))


@dataclass
class Moment:
    best: Scored
    events: list[Event]

    @property
    def interval(self) -> tuple[int, int]:
        return (min(e.interval[0] for e in self.events), max(e.interval[1] for e in self.events))


def moments(scored: list[Scored]) -> list[Moment]:
    """Collapse neighbouring events that are one physical moment; rank by best score."""
    live = sorted([s for s in scored if s.excluded is None], key=lambda s: s.event.interval[0])
    groups: list[Moment] = []
    for s in live:
        if groups and _same_moment(groups[-1].events[-1], s.event):
            g = groups[-1]
            g.events.append(s.event)
            if s.total > g.best.total:
                g.best = s
        else:
            groups.append(Moment(s, [s.event]))
    return sorted(groups, key=lambda g: -g.best.total)


# ---------------------------------------------------------------- search and decision


@dataclass
class Result:
    ins: Instruction
    level: str
    moments: list[Moment] = field(default_factory=list)   # ranked, kept (total >= KEEP_MIN)
    anchor: Event | None = None
    stage: str = "narrow"
    reason: str = ""

    @property
    def margin(self) -> float:
        if not self.moments:
            return 0.0
        return round(self.moments[0].best.total - (self.moments[1].best.total if len(self.moments) > 1 else 0.0), 4)


def _anchor(ins: Instruction, evs: list[Event], ref_shot: int) -> Event | None:
    """The addition that follows a "ready / like this" state."""
    cands = [e for e in evs if e.action in ("add", "pour") and e.interval[1] >= ins.ref_ms - 3_000
             and e.interval[0] <= ins.ref_ms + 20_000 and abs(e.shot - ref_shot) <= 1
             and not (ins.anchor_entity and e.certain and e.food and not lexicon2.compatible(ins.anchor_entity, e.food))]
    return min(cands, key=lambda e: abs(e.interval[0] - ins.ref_ms), default=None)


def _decide(ins: Instruction, ms: list[Moment]) -> str:
    if not ms or ms[0].best.total < SUGGEST_MIN:
        return "unresolved"
    top = ms[0].best
    margin = top.total - (ms[1].best.total if len(ms) > 1 else 0.0)
    content_ok = _content(top) >= CONTENT_MIN
    # an ingredient claim needs positive evidence of the food: named, or a look consistent with it
    # ("white powder" for flour). An unidentified food is never enough.
    food_ok = food_supports(ins, top)
    if top.total >= VERIFY_MIN and margin >= MARGIN_MIN and content_ok and food_ok:
        return "verified"
    return "suggested"


def food_supports(ins: Instruction, sc: Scored) -> bool:
    return ins.claim != "ingredient" or (sc.channels["ingredient"].value or 0.0) >= 0.7


def ground(instructions: list[Instruction], frames: list[FrameObs]) -> list[Result]:
    evs = events(frames)
    if not evs:
        return [Result(i, "unresolved", reason="No frames were readable.") for i in instructions]
    out: list[Result] = []
    prev_start: int | None = None
    for ins in instructions:
        ref_ev = min(evs, key=lambda e: abs(_signed_gap(e, ins.ref_ms)))
        ref_shot = ref_ev.shot
        anchor = _anchor(ins, evs, ref_shot) if ins.anchor_action else None
        res = Result(ins, "unresolved", anchor=anchor)
        entered: dict[str, str] = {}
        for name, before, after, shots in SEARCH:
            lo, hi = ins.ref_ms - before, ins.ref_ms + after
            if anchor is not None:
                hi = min(hi, anchor.interval[0] - 1)
            scored = []
            for e in evs:
                if e.interval[1] < lo or e.interval[0] > hi or e is anchor:
                    continue
                entered.setdefault(e.id, name)
                sc = score(ins, e, ref_shot, prev_start, entered[e.id], shots)
                if anchor is not None and e.interval[0] >= anchor.interval[0]:
                    sc.excluded = "at or after the addition"
                scored.append(sc)
            ms = [m for m in moments(scored) if m.best.total >= KEEP_MIN][:3]
            res.moments, res.stage = ms, name
            res.level = _decide(ins, ms)
            if res.level == "verified":
                break
        res.reason = explain(res)
        if res.level == "verified":
            prev_start = res.moments[0].interval[0]
        out.append(res)
    return out


# ---------------------------------------------------------------- explanations


def explain(res: Result) -> str:
    ins = res.ins
    if not res.moments:
        return "Nothing on screen near her words matches this step."
    top = res.moments[0].best
    t0 = res.moments[0].interval[0] / 1000
    bits = [c.note for k in ("action", "ingredient", "state", "temporal", "continuity")
            if (c := top.channels[k]).note and (c.value is not None or c.penalty)]
    if res.anchor is not None and res.level != "unresolved":
        bits.append(f"before the addition at {res.anchor.interval[0] / 1000:.1f} s")
    if top.channels["ingredient"].value is None and ins.entity and ins.claim == "action":
        bits.append("food not identified, which this step does not need")
    head = {"verified": f"Seen at {t0:.1f} s", "suggested": f"Best guess {t0:.1f} s",
            "unresolved": f"Weak match at {t0:.1f} s"}[res.level]
    tail = ""
    if res.level == "suggested":
        tail = (f" Not certain (score {top.total:.2f}, lead {res.margin:.2f})"
                + ("" if len(res.moments) == 1 else f"; {len(res.moments)} moments to choose from") + ".")
    return f"{head}: " + "; ".join(bits) + "." + tail


def to_candidate(m: Moment) -> Candidate:
    b = m.best
    frame_ids = [f.id for e in m.events for f in e.frames]
    return Candidate(frame_ids=frame_ids, interval_ms=m.interval, best_frame_id=b.event.best_frame_id,
                     shot=b.event.shot, support=b.support, coverage=b.coverage, total=b.total,
                     channels=list(b.channels.values()), search=b.stage)


def mentioned_foods(texts: list[str]) -> set[str]:
    out: set[str] = set()
    for t in texts:
        out |= {e.name for e in lexicon2.entities(t.split())}
        out |= {n for _, n in lexicon.find_ingredients(t.split())}
    return out
