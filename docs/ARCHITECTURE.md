# Architecture

## How a cooking video becomes a recipe

```mermaid
flowchart TD
    A["Local video"] --> B["Speech windows"]
    A --> C["Sampled frames"]
    B --> D["Voxtral transcript"]
    C --> E["Nova Pro observations"]
    D --> F["Instructions and shared food names"]
    E --> F
    F --> G{"State before an addition?"}
    G -->|Yes| H["Locate addition and trace backward"]
    G -->|No| I["Rank action candidates"]
    H --> J{"Evidence sufficient?"}
    I --> J
    J -->|Yes| K["Source clip"]
    J -->|No| L["Family review"]
    K --> M["Cook along and print"]
    L --> M
```

FastAPI runs one worker. SQLite stores the original model results, job stages, answers and usage.
The app processes the video locally. Bedrock receives audio segments, resized frames and text.
Nova Pro observes frames without the transcript. Nova Lite translates utterances and helps map
observed and spoken food names into a shared vocabulary. Family edits are applied at read time.

## Pipeline

| Stage | Module | Model calls | Output |
|---|---|---|---|
| probe | `media.probe` | — | Duration ≤ 90 s, size ≤ 60 MB, video and audio streams present |
| audio | `media.extract_audio` | — | One continuous 16 kHz mono WAV on the source timeline |
| speech | `speech.build_timeline` | Voxtral, per segment and per localisation slice | Words with times and error bounds, utterances, pointing words |
| vision | `vision.sample_times`, `vision2.observe` | Nova Pro, ≤ 8 frames per call | One observation per frame, made without the transcript |
| meaning | `meaning.translate` | Nova Lite, batched | English rendering per utterance (never used for decisions) |
| align | `transitions.run` | — | Cues, visual events, a match or an abstention per cue |
| compose | `compose2.compose` | — | Evidence records, steps, ingredients, questions, conflicts |

- Each stage's output is stored per job, so a retry resumes after the last finished stage.
- Model calls are cached by a hash of model, prompt and input bytes, so a partly finished stage
  does not pay twice.

## Speech timing without model timestamps

Voxtral on Bedrock returns text only. Asked for timestamps, it writes them as text, and those are
not trusted. All times come from the signal:

```
regions  = silencedetect(wav)                       # deterministic voice activity
segments = pad(regions, 300ms) → join(gaps ≤ 300ms) → split(>6s into 6s windows, 1.5s overlap)
for seg in segments: text[seg] = voxtral(slice(wav, seg))
tokens   = merge(segments)                          # drop tokens repeated in the time overlap
words    = interpolate(tokens within their segment) # error bound = segment length
for w in words if w is a pointing word:
    lo, hi = segment(w)
    repeat ≤ 3 times while hi − lo > 1.2s:
        L, R = first 60%, last 60% of [lo, hi]      # overlapping halves
        inL, inR = w ∈ voxtral(L), w ∈ voxtral(R)
        if inL and inR: [lo, hi] = L ∩ R; break
        elif inL: [lo, hi] = L  elif inR: [lo, hi] = R  else: break
    w.time = [lo, hi]; w.error = hi − lo
```

## Grounding in 2.3.0

2.3.0 fixes two faults that hid most steps in 2.2.2:

- **The tag particle.** The negation guard read the tag particle "ना" ("है ना?", "देखा ना") as "don't".
  That suspended 9 ordinary steps on the development clips. "ना" / "न" now negates only directly
  before a verb ("दूध ना डालें"). "नहीं" and "मत" still suspend the whole line.
- **"ye X ... ab daalo" cues.** These point at a visible thing. When the addition path shows nothing
  for one, the v2 matcher's moments are offered as suggestions, never verified. State cues
  ("aisi") still show nothing unless the view before the addition is clear.

Results on the four development clips (11 answerable cues), measured offline on stored inputs:

| | Right moment first | Right moment among choices | Wrong automatic links |
|---|---|---|---|
| 2.2.2 | 3/11 | 4/11 | 1 |
| 2.3.0 | 5/11 | 7/11 | 1 |
| Nearest timestamp | 6/11 | — | 5 |

These are development clips, not an independent test set.

## Grounding in 2.2.2

2.2.2 differs from 2.2.1 only in skipping a recipe introduction ("today I'll share a … recipe") that has no action: it names the dish and is not a step.

A possible prohibition in either transcript reading routes the line to family review.
For example, “दूध मत डालना” means “do not add milk.” The original audio remains
available. The step has no inferred action, quantity or visual match. Compound
conditions may also trigger review. This cannot recover a negation missing from
both readings.

The instruction parser routes each step to one of two matchers. Ordinary actions use the
[multi-signal search](ENGINE_V2.md) with second-pass promotion disabled. Conditional cues
such as “when it looks like this, add milk” are evaluated by an explicit sequence check.

1. Assemble events from deduplicated, time-ordered observations. Find additions overlapping the
   window from 10 seconds before the spoken reference to 20 seconds after. Exclude known different
   moving ingredients. Missing or multiple plausible additions leave the cue unresolved.
2. Walk backward from the first observed addition for at most three seconds. Stop at an intervening
   addition, a shot change within the preceding view, a gap over 1.5 seconds, an occlusion or
   visibility below 0.60. The last frame of the final continuous event supplies the visible state.
3. Automatic linking requires two named observations of the subject and two clear observations
   naming the moving ingredient. Require a visible final state, agreement with any explicit state,
   the same shot and unambiguous boundary frames. A cross-cut pair can be proposed for review.
   The v2 similarity score is diagnostic here. It does not decide this sequence check.
4. Use the first observed addition as the exclusive clip boundary. The real pour can begin between
   samples. The app displays sampled times rather than estimating a precise physical onset.
5. Families can inspect up to three suggestions or browse recorded observations. The server validates
   frame IDs against the job and the permitted interval. A family pick keeps the original engine
   level and has no invented ranking score. If a conditional step has no usable boundary, request a
   text clarification instead of guessing a timestamp.

These parameters are engineering heuristics. Repeated model observations can share errors.
[Replay results](../eval/replay-fixtures.md) use synthetic fixtures. No new real-footage accuracy
claim is supported by this test.

## Evidence record

Each step points to one `Evidence` record (`api/schema.py`):

| Field | Contents |
|---|---|
| speech | Quote, English rendering, word ids, utterance interval, pointing word and its localised interval |
| visual | Event frame ids, interval, best frame, the visible state |
| same_time_frame_id | Frame nearest the pointing word: what a same-time match would show |
| offset_ms | Visual start minus pointing-word start |
| boundary | First observed addition frame, action label and time, if available |
| score and candidates | Ranked diagnostics, individual evidence channels and score margin |
| quantity | Text, value, unit, grams, source (`spoken` / `family` / `unknown`), derivation |
| conflicts, confirmation, uncertainty, reason | |

Ids are checked against the source before the recipe is returned. Clip intervals are computed in
code and clamped to the media.

## Contradictions and quantities

- **Contradictions.** If the ingredient she names never appears in clear frames of the window,
  while other tracked ingredients do, the step becomes `conflict`. The original words stay
  visible and a question goes to the family. A small set of foods outside the recipe is listed so
  that mishearings (गाजर → राजमा) become visible conflicts instead of unknown words.
- **Quantities.** Vague words stay unknown. A number with a weight unit gives grams. A number with
  a utensil gives grams only when the family has calibrated that utensil, multiplied by a cited
  density. Nothing is estimated from images.

## Reliability

| Concern | Mechanism |
|---|---|
| Duplicate uploads | SHA-256 of the bytes, language and pipeline version map to one job while it is queued, running or done |
| Interruptions | On startup, running jobs become `interrupted`; `POST /retry` resumes from stored stages |
| Transient AWS errors | Exponential backoff with full jitter (4 attempts) on throttling, 5xx and network errors; validation errors fail fast |
| Spending | Per-job model-call cap (160) and a daily dollar cap (`MAX_DAILY_USD`, default $2) |
| Partial vision failure | A batch is retried once, then left unread; the recipe notes how many frames are missing and nearby steps abstain |
| Incomplete videos | No speech, no instruction or no visible anchor each produce a recipe with notes and abstentions, not an error |
| Storage | Local only; `DELETE /jobs/{id}`, `make clean`, and a purge of jobs older than `RETENTION_DAYS` on start |
| Logs | One JSON line per state change and stage, with duration and cache status; no transcripts, paths or keys |
| Repository hygiene | A test fails if media files, AWS keys or 12-digit account ids are tracked |

## Trade-offs

- **Voxtral over Transcribe.** Transcribe would give word timestamps, but it is not available on
  this account's plan. The price is phrase-level timing (about 1–2 s) and extra calls for
  localisation.
- **Frames over video input.** Nova accepts video, but per-frame observations with ids give
  checkable, cacheable evidence and let the engine, not the model, decide timing.
- **Hand-set weights.** With two clips, learning weights would overfit. Hard exclusions carry
  correctness; the score only orders what is left.
- **Local-first.** No cloud deployment is required to judge the core claim, and private footage
  stays on the user's machine.
- **No S3.** The app sends audio inline to Bedrock. The app creates no S3 objects. Check the AWS account’s logging and retention settings separately.

## Limits

- Phrase-level speech timing.
- A small kitchen vocabulary.
- One job at a time.
- Hindi and Hinglish only.
- Not yet measured on real family footage; see [EVALUATION.md](EVALUATION.md).
