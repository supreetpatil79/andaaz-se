# Architecture

## Overview

```
Browser (React + Vite + TS)            FastAPI on 127.0.0.1             Amazon Bedrock (us-east-1)
 choose → processing → cook along  ──▶  /jobs  /jobs/{id}  …        ┌─▶ Voxtral Small 24B  (speech → text)
 "Why this step?"  Puchho Dadi Se       single worker thread         ├─▶ Nova Pro           (frame observations)
                                        SQLite: jobs, stages,        └─▶ Nova Lite          (English rendering, display only)
                                        model cache, spend
                                        data/jobs/<id>/ media, frames
```

There is one process and one worker, and media stays local. Only audio pieces and resized
frames leave the machine.

## Pipeline

| Stage | Module | Model calls | Output |
|---|---|---|---|
| probe | `media.probe` | — | Duration ≤ 90 s, size ≤ 60 MB, video and audio streams present |
| audio | `media.extract_audio` | — | One continuous 16 kHz mono WAV on the source timeline |
| speech | `speech.build_timeline` | Voxtral, per segment and per localisation slice | Words with times and error bounds, utterances, pointing words |
| vision | `vision.sample_times`, `vision.observe` | Nova Pro, ≤ 8 frames per call | One observation per frame, made without the transcript |
| meaning | `meaning.translate` | Nova Lite, 1 call | English rendering per utterance (never used for decisions) |
| align | `align.ground` | — | Cues, visual events, a match or an abstention per cue |
| compose | `compose.compose` | — | Evidence records, steps, ingredients, questions, conflicts |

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

## Temporal grounding (`api/align.py`)

Pure functions, with no I/O or model calls; this is the part covered by most of the tests.

```
events = merge adjacent frames with the same action kind, ingredient, occlusion,
         similar visible state, and no edit boundary between them

for cue in cues(utterances):          # state_before_action | amount | action
  window = [cue.start − 8s, cue.end + 8s] ∩ current shot

  state_before_action ("jab gajar aisi ho jaaye, tab doodh daalna"):
    anchor = pour/add event of the action's ingredient in window, nearest to the words
    if none: abstain("can't see the milk going in")
    candidates = state/stir events in window where
        end < anchor.start                        # never after the action
        and visibility ≥ 0.3 and not a pour/gesture
        and ingredient compatible with the words
    score = 0.45·semantic + 0.25·visibility + 0.20·sequence + 0.10·proximity
        sequence = 0.3 if a later, different state or another addition sits
                   between the candidate and the anchor, else 1.0
  amount ("thoda sa ghee"):
    candidates = events in window, gestures preferred, ingredient compatible
  action ("bhuno"):
    candidates = matching action kinds in window; none → speech_only

  choose top; margin = top − best *distinct* alternative
             (neighbouring events with the same ingredient and state are one moment)
  if top < 0.65 or margin < 0.10: needs_confirmation
```

Speech is never assumed to coincide with the action. The anchor is found independently, so the
same answer comes out whether she speaks before or after the pour.

## Evidence record

Each step points to one `Evidence` record (`api/schema.py`):

| Field | Contents |
|---|---|
| speech | Quote, English rendering, word ids, utterance interval, pointing word and its localised interval |
| visual | Event frame ids, interval, best frame, the visible state |
| same_time_frame_id | Frame nearest the pointing word: what a same-time match would show |
| offset_ms | Visual start minus pointing-word start |
| score | Total, its four parts, and the margin |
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
- **No S3.** Audio pieces are sent inline to Bedrock, so nothing persists in the cloud.

## Limits

- Phrase-level speech timing.
- A small kitchen vocabulary.
- One job at a time.
- Hindi and Hinglish only.
- Not yet measured on real family footage; see [EVALUATION.md](EVALUATION.md).
