"""Score finished jobs against hand annotations.

    python -m eval.score eval/annotations/*.json [--out eval/report.md]

Methods, on the same clips and the same speech timeline:
  A  transcript only        words and the ingredients named in them; never a frame
  B  nearest timestamp      the frame at the time of the pointing word (or phrase midpoint)
  C  temporal grounding     the engine's linked frame, or nothing when it abstains

Only clips with hand annotations are scored. Every metric is printed with its denominator; a
metric with a zero denominator prints "n/a", never a number.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api import lexicon  # noqa: E402

METHODS = {"A": "A. Transcript only", "B": "B. Nearest timestamp", "C": "C. Temporal grounding (ours)"}
VISUAL_KINDS = ("state_before_action", "amount", "state")


@dataclass
class Tally:
    cues: int = 0
    answerable: int = 0
    correct: int = 0
    wrong: int = 0
    abstained: int = 0
    proposals: int = 0
    unanswerable: int = 0
    wrong_on_unanswerable: int = 0
    visual_cues: int = 0
    visual_correct: int = 0
    abs_errors_ms: list[int] = field(default_factory=list)
    ing_tp: int = 0
    ing_fp: int = 0
    ing_fn: int = 0
    con_tp: int = 0
    con_fp: int = 0
    con_fn: int = 0
    con_scored: bool = False
    numeric_amounts: int = 0
    unsupported_amounts: int = 0
    details: list[str] = field(default_factory=list)

    def add(self, o: "Tally") -> None:
        for k, v in vars(o).items():
            if isinstance(v, bool):
                setattr(self, k, getattr(self, k) or v)
            elif isinstance(v, (int, list)):
                setattr(self, k, getattr(self, k) + v)


# ---------------------------------------------------------------- matching recipe to labels


def _overlap(a, b) -> int:
    return max(0, min(a[1], b[1]) - max(a[0], b[0]))


def step_for(cue: dict, recipe: dict) -> tuple[dict, dict] | None:
    evidence = {e["id"]: e for e in recipe["evidence"]}
    best, best_ov = None, 0
    for s in recipe["steps"]:
        ev = evidence[s["evidence_id"]]
        if ev.get("speech"):
            ov = _overlap(ev["speech"]["interval_ms"], cue["speech_ms"])
            if ov > best_ov:
                best, best_ov = (s, ev), ov
    return best


def frame_ms(frame_id: str) -> int:
    return int(frame_id[1:])


def error_ms(ms: int, cue: dict) -> int:
    """Distance to the annotated reference moment if given, else to the valid interval (0 inside)."""
    if cue.get("reference_ms") is not None:
        return abs(ms - cue["reference_ms"])
    lo, hi = cue["valid_ms"]
    return 0 if lo <= ms <= hi else min(abs(ms - lo), abs(ms - hi))


def judge(ms: int | None, cue: dict, t: Tally, label: str) -> None:
    t.cues += 1
    visual = cue["kind"] in VISUAL_KINDS
    if ms is not None:
        t.proposals += 1
    if not cue["answerable"]:
        t.unanswerable += 1
        if ms is None:
            t.abstained += 1
            t.details.append(f"{label}: abstained (unanswerable: correct)")
        else:
            t.wrong_on_unanswerable += 1
            t.details.append(f"{label}: linked {ms} ms on an unanswerable cue")
        return
    t.answerable += 1
    t.visual_cues += visual
    if ms is None:
        t.abstained += 1
        t.details.append(f"{label}: abstained")
        return
    t.abs_errors_ms.append(error_ms(ms, cue))
    if cue["valid_ms"][0] <= ms <= cue["valid_ms"][1]:
        t.correct += 1
        t.visual_correct += visual
        t.details.append(f"{label}: correct ({ms} ms)")
    else:
        t.wrong += 1
        t.details.append(f"{label}: wrong ({ms} ms; valid {cue['valid_ms'][0]}–{cue['valid_ms'][1]})")


def transcript_ingredients(recipe: dict) -> set[str]:
    words = {w["id"]: w for w in recipe["words"]}
    found = set()
    for u in recipe["utterances"]:
        found |= {n for _, n in lexicon.find_ingredients([words[w]["text"] for w in u["word_ids"]])}
    return found


def prf(t: Tally, kind: str) -> tuple[int, int, int]:
    return getattr(t, f"{kind}_tp"), getattr(t, f"{kind}_fp"), getattr(t, f"{kind}_fn")


def score_clip(ann: dict, recipe: dict) -> dict[str, Tally]:
    """Score all methods with the same food names the job used, so transcript-only and
    nearest-timestamp get the open vocabulary too."""
    from api.schema import FoodName
    with lexicon.using([FoodName(**f) for f in recipe.get("foods", [])]):
        return _score_clip(ann, recipe)


def _score_clip(ann: dict, recipe: dict) -> dict[str, Tally]:
    out = {m: Tally() for m in METHODS}
    con_truth = set(ann.get("contradictions", []))
    for cue in ann["cues"]:
        label = f"{ann['clip']}#{cue['id']}"
        found = step_for(cue, recipe)
        judge(None, cue, out["A"], label)
        if found and found[1]["speech"].get("ref_ms"):
            naive = sum(found[1]["speech"]["ref_ms"]) // 2
        elif found:
            naive = sum(found[1]["speech"]["interval_ms"]) // 2
        else:
            naive = sum(cue["speech_ms"]) // 2
        if found and found[1].get("same_time_frame_id"):
            naive = frame_ms(found[1]["same_time_frame_id"])
        judge(naive, cue, out["B"], label)
        ms = None
        if found and found[0]["status"] == "linked" and found[1].get("visual"):
            ms = frame_ms(found[1]["visual"]["best_frame_id"])
        judge(ms, cue, out["C"], label)
        # Contradictions: only C detects them.
        if "contradictions" in ann:
            out["C"].con_scored = True
            flagged = bool(found and found[0]["status"] == "conflict")
            truth = cue["id"] in con_truth
            out["C"].con_tp += flagged and truth
            out["C"].con_fp += flagged and not truth
            out["C"].con_fn += truth and not flagged
    if "ingredients" in ann:
        truth = set(ann["ingredients"])
        said = transcript_ingredients(recipe)
        ours = {g["name"] for g in recipe["ingredients"]}
        for m, got in (("A", said), ("B", said), ("C", ours)):
            out[m].ing_tp += len(got & truth)
            out[m].ing_fp += len(got - truth)
            out[m].ing_fn += len(truth - got)
    for g in recipe["ingredients"]:
        q = g["quantity"]
        if q.get("value") is not None or q.get("grams") is not None:
            out["C"].numeric_amounts += 1
            if q["source"] == "unknown" or (q.get("grams") is not None and not q.get("derivation")):
                out["C"].unsupported_amounts += 1
    return out


def quantities(ann: dict, recipe: dict) -> list[dict]:
    rows = []
    by_name = {g["name"]: g for g in recipe["ingredients"]}
    for q in ann.get("quantities", []):
        got = by_name.get(q["ingredient"], {}).get("quantity", {"source": "unknown"})
        rows.append({"clip": ann["clip"], "ingredient": q["ingredient"], "said": q.get("said"),
                     "weighed_g": q.get("weighed_g"), "source": got.get("source"), "text": got.get("text"),
                     "grams": got.get("grams"),
                     "abs_error_g": (abs(got["grams"] - q["weighed_g"]) if got.get("grams") is not None
                                     and q.get("weighed_g") is not None else None)})
    return rows


# ---------------------------------------------------------------- report


def frac(n: int, d: int) -> str:
    return f"{n}/{d} ({100 * n / d:.0f}%)" if d else f"{n}/0 (n/a)"


def mae(xs: list[int]) -> str:
    return f"{sum(xs) / len(xs) / 1000:.2f} s (n={len(xs)})" if xs else "n/a (n=0)"


def pr(tp: int, fp: int, fn: int) -> str:
    p = frac(tp, tp + fp)
    r = frac(tp, tp + fn)
    return f"P {p} · R {r}"


def table(tot: dict[str, Tally]) -> list[str]:
    rows = [
        ("Temporal localisation accuracy (answerable cues)", lambda t: frac(t.correct, t.answerable)),
        ("Mean absolute timestamp error (proposals on answerable cues)", lambda t: mae(t.abs_errors_ms)),
        ("Visual cue retrieval accuracy (aisi / itna cues)", lambda t: frac(t.visual_correct, t.visual_cues)),
        ("Wrong confident links (answerable)", lambda t: str(t.wrong)),
        ("Confident links on unanswerable cues", lambda t: frac(t.wrong_on_unanswerable, t.unanswerable)),
        ("Abstention rate (all cues)", lambda t: frac(t.abstained, t.cues)),
        ("Coverage: cues given a frame", lambda t: frac(t.proposals, t.cues)),
        ("Ingredient extraction", lambda t: pr(*prf(t, "ing")) if sum(prf(t, "ing")) else "n/a (no labels)"),
        ("Contradiction detection", lambda t: pr(*prf(t, "con")) if t.con_scored else "not detected by this method"),
        ("Unsupported numeric amounts", lambda t: frac(t.unsupported_amounts, t.numeric_amounts)),
    ]
    out = ["| Metric | " + " | ".join(METHODS.values()) + " |", "|---|---|---|---|"]
    for name, f in rows:
        out.append(f"| {name} | " + " | ".join(f(tot[m]) for m in METHODS) + " |")
    return out


def report(results: list[tuple[dict, dict[str, Tally], list[dict], dict]]) -> str:
    lines = ["# Evaluation report", "", "Generated by `python -m eval.score`. Do not edit by hand.", ""]
    if not results:
        return "\n".join(lines + ["No annotated clips have been processed yet, so there are no results.", ""])
    for split in ("tuning", "heldout", "fixture"):
        rows = [r for r in results if r[0]["split"] == split]
        if not rows:
            if split != "fixture":
                lines += [f"## {split}", "", "No clips in this split.", ""]
            continue
        tot = {m: Tally() for m in METHODS}
        for _, t, _, _ in rows:
            for m in METHODS:
                tot[m].add(t[m])
        heading = {"tuning": "Tuning", "heldout": "Held-out", "fixture": "Fixtures (constructed, not real footage)"}[split]
        lines += [f"## {heading}: {len(rows)} clip(s), {tot['C'].cues} cue(s)", ""] + table(tot) + [""]
        q = [row for r in rows for row in r[2]]
        if q:
            lines += ["| Clip | Ingredient | Said | Weighed (g) | Recipe | Source | Error (g) |", "|---|---|---|---|---|---|---|"]
            for row in q:
                says = (row["text"] or "unknown") + (f" ≈ {row['grams']} g" if row["grams"] else "")
                lines.append(f"| {row['clip']} | {row['ingredient']} | {row['said'] or '—'} | "
                             f"{row['weighed_g'] if row['weighed_g'] is not None else '—'} | {says} | {row['source']} | "
                             f"{row['abs_error_g'] if row['abs_error_g'] is not None else 'n/a'} |")
            lines.append("")
        lines += ["| Clip | End-to-end latency | Live model calls | Estimated AWS cost |", "|---|---|---|---|"]
        for ann, _, _, recipe in rows:
            p = recipe["provenance"]
            live = sum(1 for c in p["calls"] if not c["cached"])
            lat = f"{p.get('latency_ms', 0) / 1000:.1f} s" if p.get("latency_ms") else "n/a"
            lines.append(f"| {ann['clip']} | {lat} | {live} | ${p['est_cost_usd']:.4f} |")
        lines += ["", "Per cue:", ""]
        for _, t, _, _ in rows:
            for m in ("B", "C"):
                lines += [f"- {m} {d}" for d in t[m].details]
        lines.append("")
    lines += ["Counts on a handful of cues are not accuracy estimates. Weights in `api/align.py` were fixed",
              "before held-out clips were scored. Latency and cost include only stages run in that job",
              "(cached stages cost nothing).", ""]
    return "\n".join(lines)


def find_recipe(ann: dict, ann_path: Path) -> dict | None:
    if ann.get("recipe"):
        p = (ann_path.parent / ann["recipe"]).resolve()
        return json.loads(p.read_text()) if p.exists() else None
    from api import store  # noqa: PLC0415
    with store.db() as c:
        row = c.execute("select id from jobs where media_sha256 = ? and state = 'done' "
                        "order by created_at desc limit 1", (ann["media_sha256"],)).fetchone()
    return store.stage_get(row["id"], "recipe") if row else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("annotations", nargs="*", type=Path)
    ap.add_argument("--out", type=Path, default=ROOT / "eval" / "report.md")
    args = ap.parse_args(argv)
    results = []
    for path in args.annotations:
        ann = json.loads(path.read_text(encoding="utf-8"))
        recipe = find_recipe(ann, path)
        if recipe is None:
            print(f"skip {path.name}: no finished job for this clip; process it first", file=sys.stderr)
            continue
        results.append((ann, score_clip(ann, recipe), quantities(ann, recipe), recipe))
    text = report(results)
    args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
