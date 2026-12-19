# Andaaz Se

Turn a short video of someone in your family cooking into a recipe that keeps their way of doing it.

When a cook says *"jab gajar aisi ho jaaye, tab doodh daalna"* ("when the carrots look like this,
add the milk"), the visual clue lives in the video, often seconds away
from the words. Andaaz Se finds the moment she meant, shows it, plays her voice separately, and
asks the family when it cannot tell.

Live: https://52-203-185-65.sslip.io

**Built on AWS:** Amazon Bedrock (Voxtral for Hindi speech, Nova Pro for vision and checking, Nova Lite
for text), Amazon S3, EC2, IAM role-based access and an Elastic IP.

## How it works

1. **Speech timeline.** One continuous 16 kHz audio track is split into overlapping pieces around
   detected speech. Voxtral (Amazon Bedrock) transcribes each piece. Times come from the audio
   pieces, not from the model. Reference words (*aisi, itna, thoda*) are localised by
   re-transcribing overlapping halves.
2. **Visual observations.** Frames are sampled at 1 fps, and at 4 fps around reference words and
   visible changes. Amazon Nova Pro describes each frame (ingredient, action, visible state,
   visibility) **without seeing the transcript**.
3. **Temporal grounding** ([`api/transitions.py`](api/transitions.py) and [`api/ground2.py`](api/ground2.py)).
   - For "when it looks like this, add milk", the milk pour is found independently. Only states
     before it are eligible, however close later frames are to the words.
   - **Why this moment?** compares the nearest sampled frame at the spoken reference with the
     selected cooking frame. The gap measures time between the two stills. The replay may start
     earlier to give context. Tap a photo to inspect it and switch views with the arrow keys.
     The first observed addition appears below. A camera cut at the addition needs family review.
   - Strong matches link automatically. For ambiguous steps, inspect up to three frames in
     **Cook along** or **Puchho Dadi Se**. Choose **Use this moment** or **None of these**.
     **Find another frame** searches the sampled timeline. **Change choice** revises a saved answer. The original model decision stays in the evidence.
4. **Evidence and questions.** Every step keeps its quote, both intervals, their offset, how any
   quantity was obtained, and why it was or wasn't linked.
   - When speech and video disagree, the step is flagged instead of overwritten.
   - *Puchho Dadi Se* turns open points into questions with the frame attached. Family answers
     update the recipe, and the original evidence stays.
5. **Quantities.** An amount is spoken, family-confirmed or unknown. Grams are computed only from
   a family-calibrated utensil and a cited density. Calibration is a library option only. The UI
   keeps family measurements in the words the cook entered.
6. **Keep a copy.** Open **Recipe card** for the whole excerpt and choose **Print / Save PDF**.
   Check the printable copy for private images and captions before sharing it. **Processing details**
   shows the run’s actual Bedrock requests and cache hits and stays out of the printed copy.

## Run locally

Requirements: Python 3.12, Node 20+, ffmpeg/ffprobe, and AWS credentials with Bedrock access in
`us-east-1` to `mistral.voxtral-small-24b-2507`, `us.amazon.nova-pro-v1:0` and `us.amazon.nova-lite-v1:0`.

```bash
make setup
make dev-api        # http://127.0.0.1:8000
make dev-web        # http://127.0.0.1:5173
```

Configuration is read from the environment; see [`.env.example`](.env.example).

| Command | What it does |
|---|---|
| `make test` | Python tests (no network) and a web build |
| `node --experimental-strip-types --test web/tests/comparison.test.mjs` | Offline frame comparison tests (Node 22.6+) |
| `make live VIDEO="/path/to/clip.mp4"` | Billable Bedrock access check with an approved video |
| `python -m eval.score eval/annotations/*.json` | Score processed clips against hand labels |
| `python -m eval.fixtures` | Score the constructed test cases (no AWS) |
| `make clean` | Delete every local job, frame, audio file and cached model output |

### Checking AWS access

Use a clip with permission for AWS processing and clear speech near the beginning.
The optional live check sends up to six seconds of audio, one resized still and the
transcript to Bedrock. It bypasses the model cache, respects spending limits and
checks for a structured response from each model. A pass establishes that the
three APIs responded. Measure recipe quality separately. Use a fresh upload and
open **Processing details** to show the actual recipe run in the demo.

## Deploy on AWS

The live site runs on one EC2 `t3.small` (Ubuntu 24.04, `us-east-1`, next to Bedrock):

- **Caddy** serves the web build, proxies `/api/*` to the API and gets a Let's Encrypt certificate.
- **FastAPI under systemd** runs the pipeline. It uses ffmpeg and SQLite on the instance disk.
- **Amazon S3** stores each finished job's video and frames in a private, encrypted bucket.
  - The browser plays them through signed links that last one hour.
  - A lifecycle rule deletes them after 2 days.
  - The instance disk is only the processing workspace. Set `ANDAAZ_BUCKET` to enable this; without it, media is served from disk.
- **An IAM instance role** allows only Bedrock invocation and object access under `jobs/` in that bucket, so there are no keys on the server.
- **An Elastic IP** gives a stable address. The hostname comes from `sslip.io`.

To set it up:

1. Launch the instance with `deploy/bootstrap.sh` as user data.
2. Open ports 80 and 443.
3. Release from a clean checkout:

```bash
deploy/release.sh <ssh-host> <site-address>
```

A public upload can spend Bedrock credit, so the daily cap (`MAX_DAILY_USD`, $2 by default) is
the main control. The service file keeps jobs for 2 days (`RETENTION_DAYS`).

## Engine versions

The default pipeline is `2.2.2`. Pick another version with `ANDAAZ_ENGINE`, then restart the API:

| Version | What it is |
|---|---|
| `2.2.2` | Default. Matches "when it looks like this" cues to the moment before the addition, and skips recipe introductions. |
| `2.1.0` | v2 matcher without the second model pass |
| `2.0.1` | v2 matcher with the model verifier (frozen) |
| `0.5.4` | Original baseline (frozen) |

Each version has its own cache key, so old jobs and reports are never rescored. To reproduce the
comparison offline, run `.venv/bin/python -m eval.replay`. Results are in
[ENGINE_V2.md](docs/ENGINE_V2.md).

## API

| Method | Path | |
|---|---|---|
| `POST` | `/jobs` | Upload an MP4 (≤ 90 s, ≤ 60 MB, with audio). Identical uploads reuse the result. |
| `GET` | `/jobs/{id}` | State, current milestone, and the recipe when done |
| `POST` | `/jobs/{id}/retry` | Resume a failed or interrupted job from its last finished stage |
| `POST` | `/jobs/{id}/answers` | Store a family answer for one evidence record |
| `GET` | `/jobs/{id}/video`, `/jobs/{id}/frames/{frame}` | Media for playback (Range supported) |
| `DELETE` | `/jobs/{id}` | Delete the job and all its files |

## Data and privacy

- The video stays on the machine running the API: your computer, or the EC2 instance for the
  live site, where jobs are deleted after `RETENTION_DAYS`.
- Audio pieces and resized frames are sent to Amazon Bedrock in `us-east-1`. The account's plan
  does not allow Bedrock in `ap-south-1`.
- Nothing is published.
- Raw media, transcripts and model outputs live under `data/`, which is ignored by Git.

## Limits

- The v2 comparison uses four segments of one development video. No independent family-video
  accuracy result is available. See [the comparison](docs/ENGINE_V2.md).
- Speech timing is at phrase level (about 1–2 s), not word-accurate.
- Hindi and Hinglish only, and a small kitchen vocabulary
  ([`api/lexicon.py`](api/lexicon.py)). Unlisted ingredients stay unknown.
- One job at a time, single machine.

## Docs

[Architecture](docs/ARCHITECTURE.md) · [Plan](docs/PLAN.md) · [Write-up](docs/WRITEUP.md) · [Demo script](docs/DEMO.md) ·
[Evaluation](docs/EVALUATION.md) · [Third-party](THIRD_PARTY.md)

## Built with

Claude Code (Anthropic) was used as a coding agent, to take the design to a tested, deployed system within the hackathon's three days.

## License

MIT
