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

Every metric is printed with its denominator; a zero denominator prints `n/a`.

| Metric | Definition |
|---|---|
| Temporal localisation accuracy | Proposed frame inside the valid interval / answerable cues |
| Mean absolute timestamp error | Mean distance from the proposed frame to the labelled reference moment (or to the valid interval) over proposals |
| Visual cue retrieval accuracy | Localisation accuracy on *aisi* and *itna* cues only |
| Wrong confident links | Proposals outside the valid interval |
| Confident links on unanswerable cues | Proposals where the moment cannot be seen: the failure that matters most |
| Abstention rate, coverage | Cues with no frame / all cues, and the complement |
| Ingredient extraction P/R | Recipe ingredients against the labelled list (A and B use every ingredient named in the transcript) |
| Contradiction detection P/R | Steps flagged `conflict` against the labelled cue ids where speech and video disagree |
| Unsupported numeric amounts | Amounts with a number whose source is unknown, or grams without a derivation / all numeric amounts |
| Quantity error | Absolute error in grams against the weighed amount, only where the recipe gives grams |
| Latency, cost | End-to-end processing time and estimated Bedrock cost per video, from the job's trace |

```bash
python -m eval.score eval/annotations/*.json   # real clips → eval/report.md
python -m eval.fixtures                        # constructed cases → eval/fixtures/report.md
```

## Status

**Pending: no real footage scored yet.** No real cooking clip has been processed and annotated, so there are no real-world results.
[eval/report.md](../eval/report.md) is generated from annotations and currently says so.

## Controlled fixtures (constructed, not real footage)

Five hand-built cases from the brief run through the real alignment and composition code,
scored by the same harness. They test the logic, not real-world accuracy. Full output is in
[eval/fixtures/report.md](../eval/fixtures/report.md).

Cases:
- the pointing word after the pour, and before it
- the pan hidden until the pour (unanswerable)
- गाजर misheard as राजमा
- a ghee gesture shown before the words

| Metric | A. Transcript only | B. Nearest timestamp | C. Ours |
|---|---|---|---|
| Localisation accuracy | 0/4 | 0/4 | 3/4 |
| Mean absolute error | n/a | 2.30 s (n=4) | 0.00 s (n=3) |
| Confident links on unanswerable cues | 0/1 | 1/1 | 0/1 |
| Abstention | 5/5 | 0/5 | 2/5 |
| Contradiction detection | — | — | P 1/1 · R 1/1 |

Failures and caveats:
- **C's one miss is the misheard case.** It flags the conflict and abstains instead of linking,
  by design. That costs coverage.
- **One ingredient false positive for every method** comes from that case's misheard राजमा.
- **B's error here depends on the delays chosen** when building the fixtures. It shows the
  failure mode, not its size in real kitchens.

## Live checks so far (informal, not results)

- **Engine logic.** 55 unit tests.
- **Speech, live.**
  - Three Polly-voiced Hindi lines over a test pattern were all transcribed correctly by Voxtral
    in Devanagari. Both pointing words (इतना, ऐसी) were localised to windows of about 1–2 s
    containing the word.
  - Synthetic speech is clean, so this says nothing about real kitchens.
  - In an earlier probe with brown noise mixed in, Voxtral heard गाजर as राजमा. In another
    clean probe it changed गहरा (darker) to कम (less).
- **Vision, live.** On the test-pattern clip (no food), Nova Pro reported no ingredients and full
  occlusion for all 77 frames, and every step abstained. That run cost $0.06 in 10 calls.

## Real-world footage search

- **Searched:** Wikimedia Commons, for openly licensed Indian cooking video.
- **Candidates found** (none of them gajar ka halwa):
  - *Restaurant Style Crispy Baby Corn Manchurian Recipe*, by Kitchen ke Kisse by Diksha
    (CC BY 3.0, 406 s)
  - *Recipe of mutton and fish curry in Achami dialect of Doteli language*, by Subhashish
    Panigrahi (CC BY-SA 4.0, 113 s)
  - *Indian Food with a Twist*, by Aarti Sanghavi (CC BY 3.0, English, 230 s)
- **Use if downloaded:** development only, in excerpts of up to 90 s, with attribution in
  THIRD_PARTY.md. Kept separate from demonstration footage.

## Threats to validity

- Two clips and a handful of cues: report counts, not percentages with confidence.
- The same person may label and build. Labels are written before looking at the output and
  committed first, so their timestamps in Git precede the scoring run.
- The scoring weights are heuristics chosen by hand, not learned.
