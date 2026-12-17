"""Ablation for engine v2 on annotated clips.

    python -m eval.score2 eval/annotations/*.json --version 2.0.1 --out eval/report_v2.md

Methods, per cue, on the same clips:
  A  nearest timestamp     the frame at her words (from the 0.5.4 job, as in earlier reports)
  B  frozen engine 0.5.4   the stored 0.5.4 recipe's automatic link
  C  v2, no verification   engine v2 re-run offline on the v2 job's stored inputs, verifier off
  D  v2 with verification  the stored v2 recipe (what the app shows)

Only automatic links (B: status linked; C/D: level verified) count as predictions. Suggested
candidates never count as predictions; they are scored only as top-3 and candidate recovery.
Every number prints with its denominator; a zero denominator prints n/a.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.score import error_ms, frame_ms, step_for  # noqa: E402

METHODS = {"A": "A. Nearest timestamp", "B": "B. Frozen engine 0.5.4", "C": "C. v2 multi-signal",
           "D": "D. v2 + verification"}


@dataclass
class T:
    cues: int = 0
    answerable: int = 0
    unanswerable: int = 0
    auto: int = 0                 # automatic links made (any cue)
    auto_correct: int = 0
    auto_answerable: int = 0      # automatic links on answerable cues
    auto_wrong: int = 0           # wrong link on an answerable cue, or any link on an unanswerable one
    top3: int = 0                 # answerable cues with a correct moment in the top 3
    top3_scored: bool = False
    not_auto: int = 0             # answerable cues without a correct automatic link
    recovered: int = 0            # ... of which a correct moment is among the candidates
    abstained: int = 0            # cues with no automatic link
    con_flags: int = 0
    con_false: int = 0
    con_true: int = 0
    con_truth: int = 0
    errors: list[int] = field(default_factory=list)
    calls: int = 0
    cost: float = 0.0
    latency_ms: int = 0
    runs: int = 0
    details: list[str] = field(default_factory=list)

    def add(self, o: "T") -> None:
        for k, v in vars(o).items():
            if isinstance(v, bool):
                setattr(self, k, getattr(self, k) or v)
            elif isinstance(v, (int, float, list)):
                setattr(self, k, getattr(self, k) + v)


def valid(ms: int, cue: dict) -> bool:
    return cue["valid_ms"][0] <= ms <= cue["valid_ms"][1]


def judge(t: T, cue: dict, label: str, auto_ms: int | None, cands: list[tuple[int, int]] | None,
          conflict: bool | None, truth_conflict: bool) -> None:
    t.cues += 1
    if auto_ms is None:
        t.abstained += 1
    else:
        t.auto += 1
    if conflict is not None:
        t.con_flags += conflict
        t.con_false += conflict and not truth_conflict
        t.con_true += conflict and truth_conflict
        t.con_truth += truth_conflict
    if not cue["answerable"]:
        t.unanswerable += 1
        if auto_ms is not None:
            t.auto_wrong += 1
        t.details.append(f"{label}: {'linked on an unanswerable cue' if auto_ms is not None else 'no link (correct)'}")
        return
    t.answerable += 1
    ok = auto_ms is not None and valid(auto_ms, cue)
    if auto_ms is not None:
        t.auto_answerable += 1
        t.errors.append(error_ms(auto_ms, cue))
        t.auto_correct += ok
        t.auto_wrong += not ok
    in3 = None
    if cands is not None:
        t.top3_scored = True
        in3 = ok or any(_hits(iv, cue) for iv in cands[:3])
        t.top3 += in3
        if not ok:
            t.not_auto += 1
            t.recovered += any(_hits(iv, cue) for iv in cands[:3])
    state = "correct" if ok else "wrong" if auto_ms is not None else "no link"
    extra = f" ({auto_ms} ms)" if auto_ms is not None else ""
    top = "" if in3 is None else f"; top-3 {'has' if in3 else 'lacks'} it"
    t.details.append(f"{label}: {state}{extra}{top}")


def _hits(iv: tuple[int, int], cue: dict) -> bool:
    lo, hi = cue["valid_ms"]
    return iv[0] <= hi and iv[1] >= lo


def find_job(sha: str, version: str) -> tuple[str, dict] | None:
    from api import store  # noqa: PLC0415
    with store.db() as c:
        rows = c.execute("select id from jobs where media_sha256 = ? and state = 'done' order by created_at desc",
                         (sha,)).fetchall()
    for r in rows:
        rec = store.stage_get(r["id"], "recipe")
        if rec and rec["provenance"]["pipeline_version"] == version:
            return r["id"], rec
    return None


def cost_run(sha: str, version: str) -> dict | None:
    """The run of this version that made the most live calls: its cost and latency are the real
    ones, not a rerun served from the call cache."""
    from api import store  # noqa: PLC0415
    with store.db() as c:
        rows = c.execute("select id from jobs where media_sha256 = ? and state = 'done'", (sha,)).fetchall()
    best = None
    for r in rows:
        rec = store.stage_get(r["id"], "recipe")
        if rec and rec["provenance"]["pipeline_version"] == version:
            live = sum(1 for c in rec["provenance"]["calls"] if not c.get("cached"))
            if best is None or live > best[0]:
                best = (live, rec)
    return best[1] if best else None


def offline_c(rec: dict) -> dict:
    """Engine v2 on the stored inputs with the verifier off: method C."""
    from api import engine2  # noqa: PLC0415
    from api.schema import FoodName, FrameObs, Utterance, Word  # noqa: PLC0415
    steps, evidence, _, _ = engine2.run(
        [Utterance(**u) for u in rec["utterances"]], [Word(**w) for w in rec["words"]],
        [FrameObs(**f) for f in rec["frames"]], rec["duration_ms"], names=[FoodName(**f) for f in rec.get("foods", [])])
    return {"steps": [s.model_dump(mode="json") for s in steps], "evidence": [e.model_dump(mode="json") for e in evidence]}


def v2_view(rec: dict, cue: dict, pre: bool) -> tuple[int | None, list[tuple[int, int]], bool]:
    found = step_for(cue, rec)
    if not found:
        return None, [], False
    s, ev = found
    conflict = any(c["kind"] == "ingredient" for c in ev["conflicts"])
    level = ev.get("level_before_verify") if pre else ev.get("level")
    auto = frame_ms(ev["visual"]["best_frame_id"]) if level == "verified" and ev.get("visual") else None
    if pre and level == "verified" and ev.get("candidates"):
        auto = frame_ms(ev["candidates"][0]["best_frame_id"])
    cands = [tuple(c["interval_ms"]) for c in ev.get("candidates", [])]
    return auto, cands, conflict


def score(ann: dict, b_rec: dict, d_rec: dict, b_cost: dict | None = None, d_cost: dict | None = None) -> dict[str, T]:
    out = {m: T() for m in METHODS}
    truth = set(ann.get("contradictions", []))
    c_rec = {**d_rec, **offline_c(d_rec)}
    for cue in ann["cues"]:
        label = f"{ann['clip']}#{cue['id']}"
        tc = cue["id"] in truth
        fb = step_for(cue, b_rec)
        naive = None
        if fb:
            ev = fb[1]
            naive = frame_ms(ev["same_time_frame_id"]) if ev.get("same_time_frame_id") else sum(ev["speech"]["interval_ms"]) // 2
        else:
            naive = sum(cue["speech_ms"]) // 2
        judge(out["A"], cue, label, naive, None, None, tc)
        b_auto = frame_ms(fb[1]["visual"]["best_frame_id"]) if fb and fb[0]["status"] == "linked" and fb[1].get("visual") else None
        judge(out["B"], cue, label, b_auto, None, bool(fb and fb[0]["status"] == "conflict"), tc)
        auto, cands, con = v2_view(c_rec, cue, pre=True)
        judge(out["C"], cue, label, auto, cands, con, tc)
        auto, cands, con = v2_view(d_rec, cue, pre=False)
        judge(out["D"], cue, label, auto, cands, con, tc)
    for m, rec in (("B", b_cost or b_rec), ("D", d_cost or d_rec), ("C", d_cost or d_rec)):
        p = rec["provenance"]
        calls = [c for c in p["calls"] if not (m == "C" and c["stage"] == "verify")]
        out[m].calls += sum(1 for c in calls if not c.get("cached"))
        out[m].cost += sum(_usd(c) for c in calls if not c.get("cached"))
        out[m].latency_ms += p["latency_ms"] - (sum(c.get("latency_ms", 0) for c in p["calls"] if c["stage"] == "verify")
                                                 if m == "C" else 0)
        out[m].runs += 1
    return out


def _usd(call: dict) -> float:
    from api.bedrock import PRICES  # noqa: PLC0415
    pin, pout = PRICES.get(call["model"], (0.0, 0.0))
    return (call.get("input_tokens", 0) * pin + call.get("output_tokens", 0) * pout) / 1_000_000


def frac(n: int, d: int) -> str:
    return "n/a" if d == 0 else f"{n}/{d} ({100 * n / d:.0f}%)"


def table(tot: dict[str, T]) -> list[str]:
    rows = [
        ("Top-1 correct (answerable)", lambda t: frac(t.auto_correct, t.answerable)),
        ("Top-3 contains the moment", lambda t: frac(t.top3, t.answerable) if t.top3_scored else "n/a (one answer)"),
        ("Automatic-link precision", lambda t: frac(t.auto_correct, t.auto)),
        ("Automatic coverage (answerable)", lambda t: frac(t.auto_answerable, t.answerable)),
        ("Incorrect confident links", lambda t: str(t.auto_wrong)),
        ("False contradictions (per cue)", lambda t: frac(t.con_false, t.cues)),
        ("Abstention (no automatic link)", lambda t: frac(t.abstained, t.cues)),
        ("Median error of automatic links", lambda t: f"{statistics.median(t.errors) / 1000:.2f} s (n={len(t.errors)})" if t.errors else "n/a"),
        ("Candidate recovery", lambda t: frac(t.recovered, t.not_auto) if t.top3_scored else "n/a"),
        ("Live model calls (first run)", lambda t: str(t.calls) if t.runs else "0 (no model)"),
        ("Cost (first run)", lambda t: f"${t.cost:.3f}" if t.runs else "$0"),
        ("Pipeline latency (first run)", lambda t: f"{t.latency_ms / 1000:.0f} s" if t.runs else "—"),
    ]
    out = ["| Metric | " + " | ".join(METHODS.values()) + " |", "|---" * (len(METHODS) + 1) + "|"]
    for name, fn in rows:
        cells = []
        for m in METHODS:
            t = tot[m]
            if name.startswith("False contradictions") and m == "A":
                cells.append("n/a (never flags)")
            else:
                cells.append(fn(t))
        out.append(f"| {name} | " + " | ".join(cells) + " |")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("annotations", nargs="+", type=Path)
    ap.add_argument("--version", required=True, help="engine v2 pipeline_version to score (method D)")
    ap.add_argument("--baseline", default="0.5.4")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    lines = [f"# Engine v2 ablation ({args.version} vs {args.baseline})", "",
             "Generated by `python -m eval.score2`. Development data only: every clip below comes from the one "
             "babycorn video that engine v2 was developed against. No unseen footage is scored here, so these "
             "numbers are not independent validation.", ""]
    total = {m: T() for m in METHODS}
    per = []
    for path in args.annotations:
        ann = json.loads(path.read_text())
        b = find_job(ann["media_sha256"], args.baseline)
        d = find_job(ann["media_sha256"], args.version)
        if not (b and d):
            lines.append(f"- {ann['clip']}: skipped (missing {'baseline' if not b else 'v2'} run)")
            continue
        res = score(ann, b[1], d[1], cost_run(ann["media_sha256"], args.baseline),
                    cost_run(ann["media_sha256"], args.version))
        per.append((ann, res))
        for m in METHODS:
            total[m].add(res[m])
    lines += ["## All development clips", ""] + table(total) + [""]
    for ann, res in per:
        lines += [f"## {ann['clip']} (annotation split: {ann.get('split')})", ""] + table(res) + ["", "Per cue:", ""]
        for m in METHODS:
            lines += [f"- {m}: " + "; ".join(d.split("#", 1)[1] for d in res[m].details)]
        lines.append("")
    text = "\n".join(lines) + "\n"
    if args.out:
        args.out.write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
