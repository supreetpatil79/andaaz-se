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

**No family footage yet.** One openly licensed real recording has been split into segments:
- **Tuning** (90–180 s, and 240–330 s after its one held-out run): used to find and fix bugs.
- **Held-out run 1** (240–330 s, engine `engine-frozen-0.4.0`): ours 0/3, nearest timestamp 1/3.
- **Held-out run 2** (0–90 s and 330–406 s, engine `engine-frozen-0.5.4`): ours 1/6, nearest
  timestamp 3/6.

All segments share one cook, kitchen and dish, so none is an independent clip. **Across both
held-out runs ours localised 1/9 cues and made 0 wrong confident links; nearest timestamp
localised 4/9 and made 5 wrong confident links.** Ours is safe but, on unseen footage, rarely
useful yet. Details below.

## Real footage: licensed development clip (tuning, in-sample)

Clip: a 90 s excerpt (90–180 s) of *Restaurant Style Crispy Baby Corn Manchurian Recipe*, by
Kitchen ke Kisse by Diksha, CC BY 3.0, via Wikimedia Commons. Provenance and checksums are in
[eval/external/SOURCES.md](../eval/external/SOURCES.md).
- It has Hindi voiceover narration over overhead footage.
- Labels were committed before the first run (commit `4aa7e23`). They were written by the
  coding assistant from 1 fps contact sheets; speech spans are approximate.
- There are two answerable pointing-word cues: *थोड़ा सा नमक* (a little salt) and *थोड़ा सा
  और मैदा* (a little more maida).

| Run | Ours: right moment | Ours: mean error | Nearest timestamp: right moment | Nearest timestamp: mean error | Ingredient recall (ours) |
|---|---|---|---|---|---|
| Baseline (pipeline 0.2.0, before any change) | 0/2 (abstained on both) | n/a | 2/2 | 1.20 s | 0/6 |
| After fixes (pipeline 0.3.2) | 2/2 | 0.45 s (n=2) | 1/2 | 1.71 s (n=2) | 6/6 (precision 6/7) |
| Duplicate-link fix (pipeline 0.4.0, frozen for held-out) | 2/2 | 0.45 s (n=2) | 1/2 | 1.71 s (n=2) | 6/6 (precision 6/7) |

The baseline's nearest-timestamp result differs between runs because the speech timeline changed.

What the baseline exposed, and what changed:

| Failure seen | Cause | Change (with regression test) |
|---|---|---|
| Garbled quotes ("थोड़ा अब सा हम नमक थोड़ा और सा") | Overlapping audio pieces worded the overlap differently; both were kept and interleaved | Fuzzy seam alignment, falling back to a cut at the middle of the overlap |
| Ingredient recall 0/6 | Vocabulary covered only gajar halwa | Added salt, spices, flours, oil, baby corn, and two-word names |
| Vision named baby corn "banana" or "potatoes" | The model guessed unfamiliar food | Prompt asks it to describe unsure foods; flours, salt and sugar count as one "white powder" group |
| Salt cue flagged as a false contradiction | Salt appeared only in the action text ("pouring salt") | Action text names the food being added |
| "3 tablespoon cornflour" lost | One "नहीं" elsewhere in the sentence dropped it | Negation applies only to the verb it follows |
| Maida cue abstained (margin 0.007) | One pour split by a frame described differently | Same action on the same food less than 1 s apart counts as one moment |

Still wrong after the fixes:
- **Duplicate link (fixed in 0.4.0).** The cook talked for 22 s without a long pause, so
  "3 टेबलस्पून कॉर्नफ्लोर…" (33 s) and "थोड़ा सा और … ऐड कर दें" (52 s) became one step, and the
  33 s quote showed the 54.9 s pour. Fix:
  - Speech now also splits at a short pause before a clause opener (तो, अगर, फिर, अब).
  - One visual moment grounds one instruction, unless the two are a repeat of the same
    instruction (compatible food, said within 10 s). Advice ("add a little more") followed by
    narration ("I added a little more maida") legitimately shares the one pour.
  - The 33 s sentence now asks the family (margin 0.09) instead of borrowing the later pour.
- **Not visually linked.** Red chilli, mixing and frying steps were not linked (`speech_only`).
- **One ingredient "false positive": oil.** It is used on screen at 71 s, but it was missing from
  the labels. The labels were not changed after scoring.
- **Salt amount.** The salt was said as "थोड़ा सा", so it correctly stays unknown and is asked
  of the family.

Cost and latency on a cold run of the 90 s clip (pipeline 0.3.0):
- 215 s end to end, of which 210 s was vision.
- About 57 model calls.
- $0.133 estimated.
- The first run (0.2.0) took 270 s and cost $0.136.
- Re-runs reuse cached calls: 32 s, $0.00.

## Real footage: held-out segment (frozen engine, one run)

Clip: 240–330 s of the same recording (ginger and garlic, capsicum and onion, five sauces, cornflour slurry).
- Labels were committed in `5b82c00`, after the engine was frozen and before the run.
- Commons has no independent, openly licensed Hindi home-cooking video, so this is the best
  held-out data available. It tests unseen frames and vocabulary, not a new cook or kitchen.

| Metric | A. Transcript only | B. Nearest timestamp | C. Ours |
|---|---|---|---|
| Right moment (answerable cues) | 0/3 | 1/3 | 0/3 |
| Wrong confident links | 0 | 2 | 0 |
| Abstained | 3/3 | 0/3 | 3/3 |
| Ingredient recall | 6/11 | 6/11 | 3/11 |
| Contradiction precision | n/a | n/a | 0/1 (one false alarm) |
| Latency, live calls, cost | | | 168.8 s, 60 calls, $0.134 |

Why ours failed (diagnosed after the run; not fixed against this segment):
1. **Closed vocabulary.** "Sauce", capsicum, vinegar and the sauces are not in the lexicon, and
   vision described foods ("brown mixture", "pale yellow pieces") rather than naming them. With
   no shared food name, the engine cannot link. The "yah sauce ka mixture taiyar hai" cue is
   exactly the hero pattern (state before a pour) and was lost this way.
2. **"ये/यह" not treated as pointing at a state**, and "रोस्ट" (roast) not a known verb, so
   "ye adrak aur lahsun" produced no cue.
3. **Contradiction from absence.** Water was not seen near "थोड़े से पानी" while onions
   were, so a "said water, saw onion" contradiction was raised. A contradiction should need a
   positive sighting of a different food being added, not just a missing one.
4. **"टमाटो सॉस" read as tomato**, and red sauce read as chilli powder: a second false
   contradiction candidate.

What held: the engine failed safe (no wrong confident links). On unfamiliar food it is no more
useful than abstaining, and the recall gap matters for a product meant for any family's recipe.

Next step (needs a new held-out clip once done): open-vocabulary food matching (normalise the
food names from speech and vision through one model call into shared names), pointing at a state
with ye/yah, and contradictions only on positive evidence. The remaining unused segments of
this recording (0–90 s, 330–406 s) are the last held-out material from this source; real family
footage remains the decisive test.

## Real footage: held-out run 2 (frozen engine 0.5.4, one run)

Built after run 1 to fix its causes:
- Open-vocabulary food names (one Nova Lite call; descriptive vision labels get spoken foods
  only as plausible readings, never certain).
- "ye/yah + food" as a pointing cue.
- Contradictions only when a food the vision model names outright was never mentioned.
- The pour after a state may sit in the next shot.

These were developed on 90–180 s and 240–330 s. Labels for 0–90 s and 330–406 s were committed
in `bd12915`, after the freeze and before the run.

| Metric | A. Transcript only | B. Nearest timestamp | C. Ours |
|---|---|---|---|
| Right moment (answerable cues) | 0/6 | 3/6 | 1/6 |
| Wrong confident links | 0 | 3 | 0 |
| Abstained | 6/6 | 0/6 | 5/6 |
| Ingredient recall | 6/6 | 6/6 | 5/6 |
| Contradiction precision | n/a | n/a | 0/2 (two false alarms) |
| Latency, live calls, cost | | | 224 s / 64 calls / $0.135 and 243 s / 71 calls / $0.146 |

Why ours missed (diagnosed after the run, not fixed):
1. **Vision did not name the food.** Whole and boiled baby corn were never identified; the
   foods named in 0–90 s were water and onions only. Five of six misses need a visible food.
2. **Speech errors removed the pointing words.** Voxtral heard "इसे ऐसे डायगनली कट करें" as
   "प्याज़ को डायगनल में काटें" (so "aise" was lost) and dropped "ये" from "ये बेबीकॉर्न".
3. **The pointer took a modifier.** In "यह चिली वाली ग्रेवी", the cue pointed at chilli, not
   gravy. "Ready" and "now add the corn" also fell into two sentences, so the state-before-pour
   pattern could not form.
4. **False contradictions.** Capsicum sits in the pan but is never named in this excerpt (she
   names it in another segment). A food already present is no surprise; only a food *being
   added* that she never names should count.

What this means: the timing logic is not the bottleneck on this footage. Recognising the food
on screen, and hearing the pointing words, are. This recording has no unused material left, so
any further fix needs new footage to test it.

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
