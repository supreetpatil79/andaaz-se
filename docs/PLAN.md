# Andaaz Se: engineering plan

Status at writing: Thu 17 Dec 2026, 19:00 IST. Deadline: Sun 20 Dec, 23:59 IST (form). ~77 h left.

Objective: evidence-grounded multimodal temporal reasoning over family cooking videos. The hero
moment: the cook says "Jab gajar aisi ho jaaye, tab doodh daalna" several seconds after showing
the pan; "Show me what she meant" plays the carrots just before the milk went in, and "Hear the
line" plays her voice.

## 1. Verified environment (not assumed)

| Item | Result | How checked |
|---|---|---|
| Tooling | ffmpeg/ffprobe 8.0.1, Python 3.11/3.12, Node 25, SAM 1.166; no Docker | `--version` |
| AWS plan | Free plan, $78.14 credits remaining | `freetier get-account-plan-state` |
| Amazon Transcribe | **Blocked** (`SubscriptionRequiredException`) | live call, ap-south-1 |
| Bedrock, ap-south-1 | **Blocked** ("Operation not allowed") for every model | live call |
| Bedrock, us-east-1 | Nova Lite/Pro, Nova 2 Lite: OK. Voxtral Small 24B (`mistral.voxtral-small-24b-2507`): OK, audio input works. Anthropic models: need use-case form. | live calls |
| Nova quotas (us-east-1) | Pro 1M TPM / 250 RPM; Lite 4M TPM | Service Quotas |
| Rekognition, Polly, S3, DynamoDB, Lambda, Location | OK | live calls |

### Voxtral findings that change the design

1. **No native timestamps.** `response_format: verbose_json` and timestamp granularities are
   rejected. When asked in the prompt it emits times, but those are model-generated text. Per the
   correctness rule (no model-invented timestamps) they are recorded only as a diagnostic and
   never used for alignment.
2. **Clean Hindi/Hinglish:** verbatim and correct on synthetic speech (~1 s, ~420 prompt tokens
   for a 5 s clip).
3. **Noise:** with brown noise mixed in, it transcribed गाजर (carrot) as राजमा (kidney beans).
   Speech is therefore never the sole source of the ingredient; vision is independent, and the
   disagreement is surfaced (see contradiction detection).
4. Synthetic speech is not evidence of real-kitchen performance. Real accuracy is measured on the
   annotated clips and reported as found.

Consequence: speech timing comes from the **audio signal**, not the model. See §3.2.

## 2. Challenged assumptions

| Assumption in brief | Problem | Decision |
|---|---|---|
| Transcribe `hi-IN` is the speech path | Blocked on this account; user will not upgrade | Voxtral on Bedrock is primary; timing from signal analysis |
| Word-level timestamps are available | Not from Voxtral | Phrase timing from voice-activity regions; keyword localisation by overlapping bisection (§3.2), error bound recorded per word |
| Bedrock in Mumbai | Blocked | Bedrock calls go to us-east-1; video stays local; only selected resized frames and audio segments leave the machine |
| Score weights 0.45/0.25/0.20/0.10 | With ~2 clips any tuning overfits | Kept as documented initial heuristics; hard exclusions carry correctness; weights frozen before the held-out clip is scored |
| Browser recording is primary | Codec variance (webm/opus vs mp4) | MP4 upload first; recording transcodes via ffmpeg later |
| "Family video" exists | Largest delivery risk | Human action H1 by Fri 12:00; synthetic-only fallback is disclosed as such |
| Strands Agents is required | Only if it orchestrates tools meaningfully | Used only to phrase steps and Puchho Dadi questions through ID-validating tools; deterministic fallback if it fails |

## 3. Architecture

```
Browser (React + Vite + TS, mobile-first)
  │  POST /jobs (MP4)  GET /jobs/{id}  GET /media/{id} (Range)  POST /jobs/{id}/confirmations
  ▼
FastAPI (one process, 127.0.0.1, CORS locked to the dev origin)
  │  SQLite: jobs, stage cache, observations, evidence, confirmations
  ▼
Worker thread (one job at a time, stages cached by content hash)
  1 probe      ffprobe: duration ≤ 90 s, ≤ 60 MB, h264/hevc video + audio stream present
  2 audio      ffmpeg: one continuous 16 kHz mono WAV on the source timeline
  3 voice      deterministic VAD (ffmpeg silencedetect + energy) → speech regions [ms]
  4 speech     overlapping segments over speech regions → S3 (private, random keys, 1-day lifecycle)
               → Voxtral (us-east-1) → text per segment → overlap merge → utterances
  5 localise   bisection over overlapping sub-windows for reference words (aisi, itna, thoda…)
  6 frames     adaptive extraction: 1 fps base + 4 fps around speech refs and visual change peaks
  7 eyes       Nova Pro (us-east-1), ≤ 8 ordered frames per call, transcript NOT included,
               strict JSON per frame id; malformed → one retry → explicit partial
  8 align      pure function: events, hard exclusions, score, choose or abstain
  9 conflicts  speech-vs-vision contradiction detection
 10 compose    evidence records → steps; Strands agent phrases text via validating tools
 11 quantity   deterministic conversion with family calibration + density table; else unknown
```

### 3.1 Data handling
Video never leaves the machine. Audio segments go to a private S3 bucket (SSE-S3, block public
access, random keys, lifecycle delete after 1 day, deleted on `DELETE /jobs/{id}`). Frames are
sent inline to Bedrock. No raw media, transcripts, account ids or signed URLs in Git or logs.

### 3.2 Speech timing without model timestamps
- **Continuous extraction:** one WAV for the whole clip; every segment is a slice with its
  source interval `[start_ms, end_ms)` preserved.
- **Overlapping segments:** speech regions from VAD, padded 300 ms; regions longer than 6 s are
  split into 6 s windows with 1.5 s overlap. Not independent fixed chunks.
- **Merge:** adjacent segment texts are merged by longest token overlap; each token keeps the
  segment ids it came from.
- **Keyword localisation:** for a reference word in a segment, re-transcribe overlapping halves
  (each 60 % of the parent) and keep the half(s) containing it, down to ≥ 1.2 s windows. The
  model only answers "what was said in this slice"; the interval comes from the slice. Cost is
  bounded (≤ 3 levels × 2 calls per reference word).
- Every word records `timing: "localised" | "interpolated"` and `error_ms`.

### 3.3 Alignment engine (pure, unit-tested, `api/align.py`)
Inputs: utterances with reference words, frame observations, known edit boundaries.
1. **Events:** adjacent frames with compatible (ingredient, action, state) merge into events with
   an interval and a best frame (highest visibility).
2. **Anchors:** for a condition-then-action phrase ("aisi ho jaaye, tab doodh daalna") find the
   action event (pour onset) independently in the search window (±8 s, clipped at edit
   boundaries).
3. **Hard exclusions:** frames at or after the anchor onset; ingredient mismatch with the phrase
   (when the phrase names one and vision is confident); occluded / visibility < 0.3; across an
   edit boundary.
4. **Score:** 0.45·semantic + 0.25·visibility + 0.20·sequence + 0.10·proximity, each in [0, 1]
   by documented rules. Heuristic, not a probability.
5. **Choose or abstain:** top < 0.65, or margin to a distinct alternative < 0.10, or anchor not
   found → `needs_confirmation` with the reason. Missing pour → never claim a pre-pour state.
6. **Gestures:** "itna / thoda sa" prefers a hand/spoon gesture event over a generic pan shot.

### 3.4 Contradiction detection (`api/conflicts.py`)
Speech ingredient vs visual ingredient in the linked event; speech action vs visual action
(e.g. "doodh daalna" but no pour seen); order inversion (spoken step order vs observed order).
Contradictions never overwrite: the step gets `status: "conflict"` and a Puchho Dadi question.

### 3.5 Quantities (`api/quantity.py`)
Sources, in priority: `family` (confirmed) > `spoken` (explicit number + unit) > `unknown`.
Grams only when deterministic: spoken unit × family-calibrated utensil volume × density table
(cited). Never from an image. Gestures produce a clip and a question, not a number.

### 3.6 Puchho Dadi Se (`api/questions.py`)
Each unresolved step yields one question with its frame and clip, e.g. "Was this how the
carrots looked before the milk?", "How much sugar is 'thoda sa' here?". Answers are stored as
confirmations; originals stay. A share text bundles questions for WhatsApp (copy only, no send).

## 4. Data contracts (`api/schema.py`, mirrored in `web/src/types.ts`)

```ts
type Word = { id: string; text: string; startMs: number; endMs: number;
              timing: "localised" | "interpolated"; errorMs: number; segmentIds: string[] }
type Utterance = { id: string; wordIds: string[]; startMs: number; endMs: number;
                   text: string; refs: string[] }        // reference word ids
type FrameObs = { id: string; ms: number; ingredients: string[]; utensil: string | null;
                  handPose: string | null; action: string; state: string;
                  visibility: number; occluded: boolean; ambiguity: string | null }
type Evidence = {
  id: string
  speech: { quote: string; meaning: string | null; wordIds: string[];
            intervalMs: [number, number] } | null
  visual: { frameIds: string[]; intervalMs: [number, number]; bestFrameId: string;
            cue: string | null } | null
  offsetMs: number | null                // visual.start − speech.start (negative = shown first)
  quantity: { text: string | null; value: number | null; unit: string | null;
              grams: number | null; source: "spoken" | "family" | "unknown";
              derivation: string | null }
  score: { total: number; semantic: number; visibility: number;
           sequence: number; proximity: number; margin: number } | null
  uncertainty: string[]                  // machine-readable reasons
  conflicts: { kind: string; speech: string; vision: string }[]
  confirmation: { status: "none" | "family_confirmed" | "family_corrected";
                  value: string | null; at: string | null }
}
type Step = {
  index: number; action: string; evidenceId: string
  status: "linked" | "speech_only" | "needs_confirmation" | "conflict"
  reason: string
  clips: { seeMs: [number, number] | null; hearMs: [number, number] | null }
}
type Recipe = { jobId: string; title: string | null; excerpt: boolean; durationMs: number;
                steps: Step[]; evidence: Evidence[]; ingredients: Ingredient[];
                questions: Question[]; provenance: RunProvenance }
```

Every id in a step is validated against the source before the recipe is returned; every clip
interval is derived in code and clamped to `[0, durationMs]`.

## 5. Evaluation (`eval/`)

- **Annotations** (`eval/annotations/<clip>.json`, hand-labelled before tuning): speech spans
  per cue, gesture intervals, last valid pre-pour interval, pour onset, occluded intervals, and
  weighed quantities (kitchen scale, grams).
- **Methods:** (A) transcript only: words, no frame; (B) midpoint frame of the phrase;
  (C) ours: select or abstain.
- **Metrics (B, C):** correct frames inside the labelled interval / answerable cues;
  abstentions; wrong confident links on obscured cues; unsupported numeric amounts.
  Quantities: exact match to the spoken or confirmed value; grams only where calibrated.
  Plus clip count, cold processing time, Bedrock calls and cost.
- **Splits:** clip 1 = tuning; clip 2 (changed timing / occluded) = held out, scored once after
  weights freeze. Reported separately. Small-sample caveat stays visible.
- **Fixture tests** (no network) are kept apart from **live AWS checks** (`-m live`).

## 6. Risk register

| # | Risk | P | Impact | Mitigation | Trigger / fallback |
|---|---|---|---|---|---|
| R1 | No real family footage by Fri 12:00 | M | Fatal to the claim | H1 today; script for the cook | Own recorded cooking clip, disclosed |
| R2 | Voxtral mishears in kitchen noise | H | Wrong ingredient/quote | Vision independent; contradiction flag; quote shown verbatim | Manual timed caption editor, disclosed |
| R3 | Keyword localisation too coarse (> 1.5 s) | M | Speech clip off | Bisection depth 3; error bound shown | "Hear the line" plays the whole utterance |
| R4 | Nova misreads carrot state / occlusion | M | Wrong frame | Abstain thresholds; held-out eval | Human-assisted cue picker, labelled |
| R5 | Bedrock throttling / cost | L | Slow demo | Stage cache by hash; ≤ 8 frames/call; request caps; spend log | Replay saved run, labelled "cached" |
| R6 | Strands + Nova tool use unreliable | M | Phrasing fails | ID-validating tools; deterministic templates | Drop Strands; disclose |
| R7 | Browser recording codecs | M | Upload fails | MP4 first; ffmpeg transcode | Upload only |
| R8 | Fast-track eligibility timing | M | No interview path | H3 today | Email organisers |
| R9 | Scope creep | H | Unfinished demo | Freeze Sat 14:00 | Cut list (§8) |
| R10 | Rules / disclosure | L | Disqualification | Honest history, AI tools credited in WRITEUP and THIRD_PARTY | — |

## 7. Execution order and milestones

| # | When (IST) | Milestone | Done when |
|---|---|---|---|
| M0 | Thu 19:00–20:00 | Repo, plan, env, S3 bucket with lifecycle, spend log | bucket private; live Voxtral + Nova smoke saved (redacted) |
| M1 | Thu 20:00–Fri 01:00 | Ingest + speech timeline | MP4 → probe → WAV → VAD → overlapping segments → Voxtral → merged utterances with localised refs; tests for bounds, overlap merge, punctuation |
| M2 | Fri 09:00–14:00 | Eyes + alignment | adaptive frames → Nova observations (cached) → `align()` passes fixture suite: delayed speech, gesture-first, repeated stirring, post-pour exclusion, occlusion, two plausible matches, nonexistent ids |
| **Gate** | **Fri 14:00** | One real visual match where speech and frame times differ | else stop UI work and fix matching |
| M3 | Fri 14:00–22:00 | Evidence, conflicts, quantities, questions, compose, API | `GET /jobs/{id}` returns validated Recipe; duplicate job reuses stages; restart marks interrupted jobs retryable |
| M4 | Fri 16:00–Sat 12:00 | Web app (parallel, against the contract) | upload → milestones → cook-along; seek/loop/cancel; Puchho Dadi confirm; 390 px and 1440 px |
| M5 | Sat 09:00–14:00 | Evaluation on both clips, baselines, fixes | `eval/report.md` generated from annotations |
| **Freeze** | **Sat 14:00** | Core features frozen | only fixes after this |
| M6 | Sat 14:00–22:00 | Phone test, browser recording (if green), README, WRITEUP, EVALUATION, THIRD_PARTY | fresh-clone install works |
| M7 | Sun 09:00–15:00 | Record 165 s demo; re-record failures | claims match screen |
| M8 | Sun 15:00–20:00 | Public repo, secret scan, signed-out checks, YouTube, submit | confirmation saved |

## 8. Cuts, in order
Browser recording → Strands (templates instead) → question share text → serving/density
conversion beyond the hero recipe → second recipe. Never cut: evidence records, abstention,
real AWS calls, the held-out clip, disclosure, submission buffer.

## 9. Human actions

| # | Action | By |
|---|---|---|
| H1 | Record 45–90 s landscape MP4 of real gajar halwa cooking (pan + hands, natural talk, a "thoda sa" gesture, spoon through carrots before milk, a delayed "aisi", the pour, a finish cue). Weigh ghee/sugar/milk/carrots before they go in. Written permission for AWS processing, public demo, redistribution. | Fri 12:00 |
| H2 | Second take with changed timing or the pan partly blocked. Not shown to me until the weights freeze. | Fri 18:00 |
| H3 | AWS Builder Center student verification; confirm 2027/2028 graduation; check-in on the event page. | Today |
| H4 | One first-time cook to test the phone flow without coaching (optional; omitted if none). | Sat |
| H5 | Make the repo public, upload the YouTube video, submit the form. | Sun |

## 10. Commands
```bash
make dev        # API on 127.0.0.1:8000 + web on :5173
make test       # fixture tests only (no network)
make live       # live AWS smoke checks (costs cents)
make eval       # score annotated clips → eval/report.md
make clean      # delete local job data, S3 objects owned by this app
```
