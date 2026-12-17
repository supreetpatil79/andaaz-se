"""Score finished jobs against hand annotations.

    python -m eval.score eval/annotations/*.json [--out eval/report.md]

Three methods are compared on the same clips and the same speech timeline:
  A  transcript only     words, no frame (what a plain transcript gives a cook)
  B  same-time frame     the frame at the midpoint of the spoken phrase
  C  ours                temporal grounding with abstention

Annotations are written by hand before tuning (see eval/annotations/README.md). Only counts that
come from real annotated clips are reported; with no annotations the report says so.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Tally:
    answerable: int = 0
    correct: int = 0
    wrong: int = 0             # confident link outside the valid interval
    abstained: int = 0
    unanswerable: int = 0
    wrong_on_unanswerable: int = 0
    details: list[str] = field(default_factory=list)

    def add(self, other: "Tally") -> None:
        for k in ("answerable", "correct", "wrong", "abstained", "unanswerable", "wrong_on_unanswerable"):
            setattr(self, k, getattr(self, k) + getattr(other, k))
        self.details += other.details


def _overlap(a: list[int], b: list[int]) -> int:
    return max(0, min(a[1], b[1]) - max(a[0], b[0]))


def _step_for(cue: dict, recipe: dict) -> tuple[dict, dict] | None:
    """The step whose spoken interval overlaps the annotated speech span the most."""
    evidence = {e["id"]: e for e in recipe["evidence"]}
    best, best_ov = None, 0
    for s in recipe["steps"]:
        ev = evidence[s["evidence_id"]]
        if not ev.get("speech"):
            continue
        ov = _overlap(ev["speech"]["interval_ms"], cue["speech_ms"])
        if ov > best_ov:
            best, best_ov = (s, ev), ov
    return best


def _frame_ms(recipe: dict, frame_id: str) -> int:
    return int(frame_id[1:])


def judge(ms: int | None, cue: dict, t: Tally, label: str) -> None:
    """Record one proposal (a time in ms, or None for abstain) against one cue."""
    if cue["answerable"]:
        t.answerable += 1
        if ms is None:
            t.abstained += 1
            t.details.append(f"{label}: abstained")
        elif cue["valid_ms"][0] <= ms <= cue["valid_ms"][1]:
            t.correct += 1
            t.details.append(f"{label}: correct ({ms} ms)")
        else:
            t.wrong += 1
            t.details.append(f"{label}: wrong ({ms} ms, valid {cue['valid_ms']})")
    else:
        t.unanswerable += 1
        if ms is None:
            t.abstained += 1
            t.details.append(f"{label}: abstained (correct to abstain)")
        else:
            t.wrong_on_unanswerable += 1
            t.details.append(f"{label}: confident link on an unanswerable cue ({ms} ms)")


def score_clip(ann: dict, recipe: dict) -> dict[str, Tally]:
    out = {m: Tally() for m in ("A", "B", "C")}
    for cue in ann["cues"]:
        label = f"{ann['clip']}#{cue['id']}"
        # A: a transcript has no frame.
        judge(None, cue, out["A"], label)
        # B: the frame at the same time as the words.
        mid = (cue["speech_ms"][0] + cue["speech_ms"][1]) // 2
        found = _step_for(cue, recipe)
        if found:
            mid = sum(found[1]["speech"]["interval_ms"]) // 2
        judge(mid, cue, out["B"], label)
        # C: our linked frame, or abstain.
        ms = None
        if found and found[0]["status"] == "linked" and found[1].get("visual"):
            ms = _frame_ms(recipe, found[1]["visual"]["best_frame_id"])
        judge(ms, cue, out["C"], label)
    return out


def quantities(ann: dict, recipe: dict) -> list[dict]:
    """Compare stated amounts with what was weighed. Never scores a guess as a measurement."""
    rows = []
    by_name = {g["name"]: g for g in recipe["ingredients"]}
    for q in ann.get("quantities", []):
        got = by_name.get(q["ingredient"], {}).get("quantity", {"source": "unknown"})
        rows.append({
            "clip": ann["clip"], "ingredient": q["ingredient"], "said": q.get("said"),
            "weighed_g": q.get("weighed_g"), "source": got.get("source"), "text": got.get("text"),
            "grams": got.get("grams"),
            "unsupported": got.get("grams") is not None and got.get("source") == "unknown",
        })
    return rows


def find_recipe(ann: dict, ann_path: Path) -> dict | None:
    if ann.get("recipe"):
        p = (ann_path.parent / ann["recipe"]).resolve()
        return json.loads(p.read_text()) if p.exists() else None
    sys.path.insert(0, str(ROOT))
    from api import store  # noqa: PLC0415
    with store.db() as c:
        row = c.execute("select id from jobs where media_sha256 = ? and state = 'done' "
                        "order by created_at desc limit 1", (ann["media_sha256"],)).fetchone()
    return store.stage_get(row["id"], "recipe") if row else None


def pct(n: int, d: int) -> str:
    return f"{n}/{d}" + (f" ({100 * n / d:.0f}%)" if d else "")


def report(results: list[tuple[dict, dict[str, Tally], list[dict], dict]]) -> str:
    lines = ["# Evaluation report", "", "Generated by `python -m eval.score`. Do not edit by hand.", ""]
    if not results:
        lines += ["No annotated clips have been processed yet, so there are no results.", ""]
        return "\n".join(lines)
    for split in ("tuning", "heldout"):
        rows = [r for r in results if r[0]["split"] == split]
        if not rows:
            lines += [f"## {split}", "", "No clips in this split.", ""]
            continue
        tot = {m: Tally() for m in "ABC"}
        for _, t, _, _ in rows:
            for m in "ABC":
                tot[m].add(t[m])
        lines += [f"## {split} ({len(rows)} clip{'s' if len(rows) != 1 else ''})", "",
                  "| Method | Correct frame (answerable) | Wrong confident link | Abstained | Confident link on unanswerable |",
                  "|---|---|---|---|---|"]
        names = {"A": "A. Transcript only", "B": "B. Same-time frame", "C": "C. Temporal grounding (ours)"}
        for m in "ABC":
            t = tot[m]
            lines.append(f"| {names[m]} | {pct(t.correct, t.answerable)} | {t.wrong} | {t.abstained} | "
                         f"{pct(t.wrong_on_unanswerable, t.unanswerable)} |")
        lines.append("")
        q = [row for r in rows for row in r[2]]
        if q:
            lines += ["Quantities", "", "| Clip | Ingredient | Said | Weighed (g) | Recipe says | Source | Unsupported number |",
                      "|---|---|---|---|---|---|---|"]
            for row in q:
                says = row["text"] or "unknown"
                if row["grams"]:
                    says += f" ≈ {row['grams']} g"
                lines.append(f"| {row['clip']} | {row['ingredient']} | {row['said'] or '—'} | "
                             f"{row['weighed_g'] if row['weighed_g'] is not None else '—'} | {says} | "
                             f"{row['source']} | {'yes' if row['unsupported'] else 'no'} |")
            lines.append("")
        lines += ["Run cost", ""]
        for ann, _, _, recipe in rows:
            p = recipe["provenance"]
            live = sum(1 for c in p["calls"] if not c["cached"])
            lines.append(f"- {ann['clip']}: {live} model calls, estimated ${p['est_cost_usd']:.4f}")
        lines += ["", "Per cue", ""]
        for _, t, _, _ in rows:
            for m in "BC":
                lines += [f"- {m} {d}" for d in t[m].details]
        lines.append("")
    lines += ["Small sample: these are counts on a handful of cues, not accuracy estimates. The scoring",
              "weights were fixed before the held-out clip was scored.", ""]
    return "\n".join(lines)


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
