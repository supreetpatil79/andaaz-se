"""Compare source frames from identical saved observations, offline and before family edits."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from api import engine2, transitions
from api.schema import FoodName, FrameObs, Utterance, Word
from eval.score import frame_ms, step_for
from eval.score2 import find_job

FIXTURES = Path(__file__).parent / "fixtures"
METHODS = ("Speech time", "2.1 independent", "2.2 conditional")


def predictions(rec: dict, method) -> dict:
    steps, evidence, _, _ = method.run(
        [Utterance(**u) for u in rec["utterances"]], [Word(**w) for w in rec["words"]],
        [FrameObs(**f) for f in rec["frames"]], rec["duration_ms"],
        names=[FoodName(**n) for n in rec.get("foods", [])])
    return {"steps": [s.model_dump() for s in steps], "evidence": [e.model_dump() for e in evidence]}


def rows(ann: dict, rec: dict):
    runs = [predictions(rec, m) for m in (engine2, transitions)]
    for cue in ann["cues"]:
        # Use the same speech reference for both engines and the baseline.
        found = step_for(cue, runs[0])
        ref = found[1].get("same_time_frame_id") if found else None
        if not ref and rec["frames"]:
            midpoint = sum(cue["speech_ms"]) // 2
            ref = min(rec["frames"], key=lambda f: abs(f["ms"] - midpoint))["id"]
        values = [ref]
        for run in runs:
            match = step_for(cue, run)
            visual = match[1].get("visual") if match and match[0]["status"] == "linked" else None
            values.append(visual["best_frame_id"] if visual else None)
        yield ann["clip"] + "/" + cue["id"], cue, values


def verdict(cue: dict, fid: str | None) -> str:
    if fid is None:
        return "abstained"
    if not cue["answerable"]:
        return "wrong"
    lo, hi = cue["valid_ms"]
    return "hit" if lo <= frame_ms(fid) <= hi else "wrong"


def report(items: list, source: str) -> str:
    lines = ["# Cue replay", "", source, "",
             "Each cell scores the actual still shown to the cook. A long interval overlapping the label earns no credit by itself. "
             "Family choices and suggested images are excluded. This does not score transcription or vision independently.", "",
             "| Clip / cue | Answerable | " + " | ".join(METHODS) + " |", "|---|---|---|---|---|"]
    count = [dict(hit=0, wrong=0, abstained=0) for _ in METHODS]
    n = 0
    for label, cue, values in items:
        n += int(cue["answerable"])
        cells = []
        for scores, fid in zip(count, values, strict=True):
            result = verdict(cue, fid)
            scores[result] += 1
            cells.append(f"{result} · {frame_ms(fid)} ms" if fid else result)
        lines.append(f"| {label} | {'yes' if cue['answerable'] else 'no'} | " + " | ".join(cells) + " |")
    lines.extend(["", f"Across {len(items)} cues, {n} answerable. Wrong links include any link on a hidden cue.", ""])
    for name, scores in zip(METHODS, count, strict=True):
        lines.append(f"- {name} — {scores['hit']} correct, {scores['wrong']} wrong, {scores['abstained']} abstentions.")
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("annotations", nargs="*", type=Path)
    p.add_argument("--version", default=transitions.VERSION, help="version of the stored source job")
    args = p.parse_args()
    data = []
    if args.annotations:
        source = f"Replayed saved {args.version} observations. Check recording independence before interpreting results."
        for path in args.annotations:
            ann = json.loads(path.read_text())
            found = find_job(ann["media_sha256"], args.version)
            if found is None:
                p.error(f"No matching completed {args.version} job for {path.name}. No partial score emitted.")
            data.extend(rows(ann, found[1]))
    else:
        source = "Synthetic development fixtures only. These examples are used in tests and cannot measure accuracy on new videos."
        for path in sorted(FIXTURES.glob("*.recipe.json")):
            ann = json.loads(path.with_name(path.name.replace(".recipe.json", ".json")).read_text())
            data.extend(rows(ann, json.loads(path.read_text())))
    print(report(data, source))


if __name__ == "__main__":
    main()
