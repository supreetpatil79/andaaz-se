# Andaaz Se

Turn a short video of someone in your family cooking into a recipe that keeps their way of doing it.

When a cook says *"jab gajar aisi ho jaaye, tab doodh daalna"* ("when the carrots look like this,
add the milk"), the words alone are useless: "like this" lives in the video, often seconds away
from the words. Andaaz Se finds the moment she meant, shows it, plays her voice separately, and
asks the family when it cannot tell.

## How it works

1. **Speech timeline.** One continuous 16 kHz audio track is split into overlapping pieces around
   detected speech. Voxtral (Amazon Bedrock) transcribes each piece. Times come from the audio
   pieces, not from the model. Reference words (*aisi, itna, thoda*) are localised by
   re-transcribing overlapping halves.
2. **Visual observations.** Frames are sampled at 1 fps, and at 4 fps around reference words and
   visible changes. Amazon Nova Pro describes each frame (ingredient, action, visible state,
   visibility) **without seeing the transcript**.
3. **Temporal grounding** ([`api/align.py`](api/align.py), deterministic, no model calls).
   - For "when it looks like this, add milk", the milk pour is found independently. Only states
     before it are eligible, however close later frames are to the words.
   - Hard exclusions: frames after the action, occluded frames, other ingredients, edit
     boundaries.
   - Remaining candidates are scored and the engine abstains when the evidence is weak or
     ambiguous.
4. **Evidence and questions.** Every step keeps its quote, both intervals, their offset, how any
   quantity was obtained, and why it was or wasn't linked.
   - When speech and video disagree, the step is flagged instead of overwritten.
   - *Puchho Dadi Se* turns open points into questions with the frame attached. Family answers
     update the recipe, and the original evidence stays.
5. **Quantities.** An amount is spoken, family-confirmed or unknown. Grams are computed only from
   a family-calibrated utensil and a cited density, never estimated from an image.

## Run locally

Requirements: Python 3.12, Node 20+, ffmpeg/ffprobe, and AWS credentials with Bedrock access in
`us-east-1` to `mistral.voxtral-small-24b-2507` and `amazon.nova-pro-v1`.

```bash
make setup
make dev-api        # http://127.0.0.1:8000
make dev-web        # http://127.0.0.1:5173
```

Configuration is read from the environment; see [`.env.example`](.env.example).

| Command | What it does |
|---|---|
| `make test` | Unit tests (no network) and a web build |
| `make live` | Live AWS checks (a few cents) |
| `python -m eval.score eval/annotations/*.json` | Score processed clips against hand labels |
| `python -m eval.fixtures` | Score the constructed test cases (no AWS) |
| `make clean` | Delete every local job, frame, audio file and cached model output |

## API

| Method | Path | |
|---|---|---|
| `POST` | `/jobs` | Upload an MP4 (≤ 90 s, ≤ 60 MB, with audio). Identical uploads reuse the result. |
| `GET` | `/jobs/{id}` | State, current milestone, and the recipe when done |
| `POST` | `/jobs/{id}/retry` | Resume a failed or interrupted job from its last finished stage |
| `POST` | `/jobs/{id}/confirmations` | Store a family answer for one evidence record |
| `GET` | `/jobs/{id}/video`, `/jobs/{id}/frames/{frame}` | Media for playback (Range supported) |
| `DELETE` | `/jobs/{id}` | Delete the job and all its files |

## Data and privacy

- The video stays on the machine running the API.
- Audio pieces and resized frames are sent to Amazon Bedrock in `us-east-1`. The account's plan
  does not allow Bedrock in `ap-south-1`.
- Nothing is published.
- Raw media, transcripts and model outputs live under `data/`, which is ignored by Git.

## Limits

- Tested on synthetic clips; see [docs/EVALUATION.md](docs/EVALUATION.md) for what has and
  hasn't been measured.
- Speech timing is at phrase level (about 1–2 s), not word-accurate.
- Hindi and Hinglish only, and a small kitchen vocabulary
  ([`api/lexicon.py`](api/lexicon.py)). Unlisted ingredients stay unknown.
- One job at a time, single machine.

## Docs

[Architecture](docs/ARCHITECTURE.md) · [Plan](docs/PLAN.md) · [Write-up](docs/WRITEUP.md) · [Demo script](docs/DEMO.md) ·
[Evaluation](docs/EVALUATION.md) · [Third-party](THIRD_PARTY.md)

## License

MIT
