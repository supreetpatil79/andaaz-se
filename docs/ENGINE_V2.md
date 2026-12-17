# Engine v2 (2.0.1)

Engine 0.5.4 is kept unchanged at tag `engine-frozen-0.5.4` and can still be run with
`ANDAAZ_ENGINE=0.5.4`. Engine v2 lives in new modules beside it. The baseline's code, reports,
labels and stored runs were not edited.

## Why

On held-out segments, 0.5.4 linked 1 of 9 cues and made no wrong links. Four causes:

1. Vision rarely named the food, and 0.5.4 needed a named food for a state cue.
2. Speech recognition dropped pointing words ("ye", "aise"), and 0.5.4 needed one to make a step.
3. A pointing word attached to a modifier ("yah chilli wali gravy" pointed at chilli).
4. A food already in the pan, and not mentioned, raised a contradiction.

## What changed

| Area | Module | Change |
|---|---|---|
| Vision | `api/vision2.py` | Structured observation per frame: object by appearance (unknown allowed), action, manner, utensil, container, state, transition, visibility. For additions, the action names what is moving, not what is in the pan. Frames carry a shot index from scene cuts. |
| Speech | `api/speech2.py` | Up to 6 doubtful utterances (an action on nothing, short fragments, foods named once) are transcribed again with 4 s of context. The original transcript is never changed; the new reading is stored as an alternative. |
| Instructions | `api/instructions.py` | Every utterance with an action, a state or a pointer becomes an instruction. Pointing words are used when present, never required. Negated actions, adjectival participles ("fry kiye hue") and conditional clauses without an action are not steps. "X ready hai. Ab Y daalo" anchors the state before the addition, across sentences. |
| Entities | `api/lexicon2.py` | Compound nouns resolve to their head: "chilli wali gravy" is gravy; "sauce ka mixture" is sauce; the longest name wins ("chilli sauce", not "sauce"). Prepared things (gravy, sauce, batter, tadka) can be pointed at. Pronouns ("ise", "isko") refer to the last thing named within 20 s. |
| Grounding | `api/ground2.py` | Candidates are scored on eight channels (below). The search widens in three stages and crosses camera cuts only with action or state evidence. |
| Levels | `api/ground2.py` | **Verified**: total ≥ 0.70, lead ≥ 0.08 over the next distinct moment, and action, food or look matching at ≥ 0.70. **Suggested**: up to 3 ranked moments for the family to pick. **Unresolved**: asked in Puchho Dadi Se. |
| Verification | `api/verify.py` | For suggested steps, the top candidates are resampled (start − 0.5 s, middle, end + 0.5 s) and shown to Nova Pro with the instruction. The model picks a candidate or none, and must cite frame ids from that candidate. It cannot add a moment, change an observation or supply a food identity. Answers are cached, capped at 8 per job and charged to the job's budget. |
| Contradictions | `api/compose2.py` | Each event is classed as being added, removed, transformed, present or unknown. A contradiction needs affirmative evidence: a different food clearly named in at least 2 frames being added, or shown and never mentioned. A food already present is never a contradiction. An addition nobody mentions becomes an omission question, not a conflict. |
| UI | `web/src` | Puchho Dadi Se asks "which moment?" with up to 3 frames, plus "None of these". "Why this step?" shows the level, the second look, and every channel; missing evidence is labelled as missing. |

### Scoring

| Channel | Weight | Evidence |
|---|---|---|
| action | 0.30 | spoken action vs seen action; related actions score partially; manner (diagonal, fine) adjusts it |
| ingredient | 0.20 | food named on screen (1.0), named similar (0.85), consistent look (0.7), clearly different (0, with a −0.25 penalty) |
| state | 0.15 | spoken state words (ready, thick, golden) vs the seen state and transition |
| temporal | 0.15 | asymmetric: σ = 12 s when the action follows her words, 5 s when it came before |
| sequence | 0.05 | after the previous verified step |
| place | 0.05 | spoken kadai, bowl or plate vs the seen container |
| continuity | 0.05 | same shot 1.0; next shot 0.8 with action or state evidence; further shots only with the same action |
| visibility | 0.05 | the model's visibility, halved when occluded |

`support` is the weighted mean over channels **that have evidence**. `coverage` is the share of weight
with evidence. `total = support × (0.6 + 0.4 × coverage) − penalties`. A missing channel lowers
coverage, never the score itself. Weights and thresholds are constants in `api/ground2.py` and were
set once, before any clip was scored. They were not tuned per clip.

Search stages:
- **narrow**: 3 s before to 5 s after her words, same shot;
- **expanded**: 6 s before to 12 s after, adjacent shot;
- **wide**: 10 s before to 20 s after, any shot with the same action.

The search stops at the first stage that verifies. Ingredient-dependent claims ("this much salt") also
need the food supported by the frames, named or consistent in look; an unidentified food is never
enough.

## Assumptions

- The vision model's food names are sometimes wrong (baby corn has been read as banana and potato).
  A single frame's name is not trusted for a contradiction.
- Speech timing comes from silence detection and interpolation, as in 0.5.4. Without a pointing word,
  the reference moment is the action verb's interpolated time, which can be off by a few seconds.
- Verification sees the instruction, so it is only asked to choose among moments found without the
  transcript. Its choices are reported separately (method D) from the independent engine (method C).

## Limitations

- Every annotated clip comes from one public video. Engine v2 was developed with these clips, so
  results on them are development results. No unseen footage has been scored.
- Coverage of Hindi and Hinglish kitchen words is a hand-written list of general verbs, states and
  containers, layered under the per-video food names. Words outside it are missed.
- A 19 s run-on utterance still happens when speech has no pauses. Its pointing word's time is
  interpolated.
- The verifier is the same model family as the observer, so its errors are not independent.

## How to reproduce

```bash
.venv/bin/python -m pytest -q
```

```bash
ANDAAZ_ENGINE=2.0.1 .venv/bin/uvicorn api.main:app --port 8000
```

Upload each clip in `eval/external/`, then:

```bash
.venv/bin/python -m eval.score2 eval/annotations/*.json --version 2.0.1 --out eval/report_v2.md
```

## Results (development data only)

Full report: `eval/report_v2.md`. The scorer uses 4 clips and 11 answerable cues, all from the one
babycorn video. Engine v2 was developed on this video, so these are **development numbers, not
independent validation**.

History: a first run (2.0.0) on the tuning clip 090–180 exposed three general faults:
- additions were read from the pan's contents;
- a conditional clause became a step;
- the verifier promoted ingredient claims.

These were fixed and the engine frozen as 2.0.1 (tag `engine-frozen-2.0.1`). It then ran once on all
four clips. Weights and thresholds were not changed after any scoring.

| Metric | A. Nearest timestamp | B. 0.5.4 | C. v2 | D. v2 + verification |
|---|---|---|---|---|
| Top-1 correct | 6/11 | 4/11 | 3/11 | 4/11 |
| Top-3 contains the moment | — | — | 8/11 | 8/11 |
| Automatic-link precision | 6/11 | 4/4 | 3/4 | 4/7 |
| Incorrect confident links | 5 | 0 | 1 | 3 |
| False contradictions | — | 2/11 | 0/11 | 0/11 |
| Abstention | 0/11 | 7/11 | 7/11 | 4/11 |
| Candidate recovery | — | — | 5/8 | 4/7 |
| Cost, 4 clips (first run) | $0 | $0.281 | $0.425 | $0.517 |

What the numbers say:
- **Improved:**
  - false contradictions fell from 2 to 0;
  - for 8 of 11 cues, the right moment is among the ≤3 moments the family is shown (0.5.4 showed one or none);
  - the two cues the earlier report called fixable by unknown-food matching ("ye baby corn" cutting, "itna" mix) are linked.
- **Not improved:** top-1 automatic links (C 3/11 against 4/11) and precision (C made one wrong
  link, on the "aise diagonal" cue, where 0.5.4 abstained).
- **Verification (D) hurts precision:** it turned 3 suggestions into links, 1 right and 2 wrong.
  On this evidence, the second look should rank suggestions for the family, not link
  automatically. That change is deliberately not made here, because the engine is frozen. It is the
  first item for the next version.
- **Not ready for a claim of better accuracy.** Ready for independent evaluation as a
  suggest-and-confirm system (method C), with verification off or advisory.
