# Evaluation

## Question

When a cook refers to something visual ("aisi", "itna", "thoda sa"), does the system show the
right moment, and does it hold back when it can't tell?

## Methods compared

| | Method | What it shows for a spoken reference |
|---|---|---|
| A | Transcript only | The words, no frame |
| B | Same-time frame | The frame at the midpoint of the spoken phrase |
| C | Temporal grounding (ours) | The engine's linked frame, or nothing when it abstains |

All three use the same clips and the same speech timeline.

## Ground truth

Clips are labelled by hand before their output is inspected; the format is in
[eval/annotations/README.md](../eval/annotations/README.md).
- Each cue has a speech span and a *valid interval*. For "aisi … doodh daalna", that is the
  interval before the pour in which the carrots are clearly visible.
- `answerable: false` marks cues whose moment cannot be seen.
- Ingredients are weighed on a kitchen scale before they go in.

| Split | Clip | Use |
|---|---|---|
| tuning | Take 1, normal camera | Thresholds may be adjusted while looking at it |
| held-out | Take 2, changed timing or pan partly blocked | Scored once, after the weights in `api/align.py` are frozen |

## Metrics

- **Correct frames:** correct frame / answerable cues.
- **Wrong confident links:** links outside the valid interval.
- **Abstentions.**
- **Confident links on unanswerable cues:** the failure that matters most.
- **Quantities:** the recipe's amount and its source, against the weighed amount. Any gram value
  without a spoken or family source counts as unsupported.
- **Cost:** model calls and estimated cost per clip.

```bash
python -m eval.score eval/annotations/*.json   # writes eval/report.md
```

## Status

**Awaiting footage.** No real family clip has been processed, so there are no accuracy results.
[eval/report.md](../eval/report.md) is generated from annotations and currently says so.

## What has been checked so far (informal, not results)

- **Engine logic.** 37 unit tests on constructed observations cover the brief's hard cases:
  - speech after the action, and speech before it
  - post-pour exclusion and a pan hidden until the pour
  - a missing pour, repeated stirring, two plausible moments
  - edit boundaries, gesture before narration, an ingredient mismatch, a misheard ingredient
- **Speech, live.**
  - Three Polly-voiced Hindi lines over a test pattern were all transcribed correctly by Voxtral
    in Devanagari. Both reference words (इतना, ऐसी) were localised to windows of about 1–2 s
    containing the spoken word.
  - Synthetic speech is clean, so this says nothing about real kitchens.
  - In an earlier probe with brown noise mixed in, Voxtral heard गाजर as राजमा. In another
    clean probe it changed गहरा (darker) to कम (less). This is why vision is kept independent
    and contradictions are surfaced.
- **Vision, live.** On the test-pattern clip (no food), Nova Pro reported no ingredients and full
  occlusion for all 77 frames, and every step abstained. That run cost $0.06 in 10 calls.

## Threats to validity

- Two clips and a handful of cues: report counts, not percentages with confidence.
- The same person may label and build. Labels are written before looking at the output and
  committed first, so their timestamps in Git precede the scoring run.
- The scoring weights are heuristics chosen by hand, not learned.
