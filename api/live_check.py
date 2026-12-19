"""Explicit, billable Bedrock access check using a permitted clip. No transcript in stdout."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from . import bedrock, meaning, media, speech, store, vision2
from .schema import Utterance


class CheckFailed(RuntimeError):
    pass


def check(video: Path) -> bedrock.Ledger:
    duration = media.probe(video).duration_ms
    ledger = bedrock.Ledger("live-check")
    with TemporaryDirectory() as tmp, store.uncached():
        directory = Path(tmp)
        wav = media.extract_audio(video, directory / "clip.wav")
        regions = media.speech_regions(wav, duration)
        if not regions:
            raise CheckFailed("No audible region. Choose a clip with clear speech.")
        start = max(0, regions[0][0] - 150)
        end = min(duration, start + 6000)
        audio = media.slice_audio(wav, start, end, directory / "line.mp3")
        ms = (start + end) // 2
        frame = media.extract_frame(video, ms, directory / "frame.jpg")
        fid = vision2.frame_id(ms)
        text = bedrock.transcribe(audio.read_bytes(), speech.PROMPT, ledger, "speech")
        if not text.strip():
            raise CheckFailed("Voxtral returned no text. Check the spoken audio.")
        frames, failed = vision2.observe({fid: frame}, ledger)
        if failed or len(frames) != 1 or frames[0].id != fid:
            raise CheckFailed("Nova Pro did not return one usable frame observation.")
        u = Utterance(id="u000", text=text, start_ms=start, end_ms=end, word_ids=[])
        if not meaning.translate([u], ledger).get(u.id):
            raise CheckFailed("No translation from the text model. Check Nova Lite access and output.")
        expected = {("speech", bedrock.SPEECH_MODEL), ("vision", bedrock.VISION_MODEL),
                    ("meaning", bedrock.TEXT_MODEL)}
        if not expected.issubset({(c.stage, c.model) for c in ledger.calls if c.provider == "bedrock" and not c.cached}):
            raise CheckFailed("Missing uncached Bedrock calls. Check failed.")
    return ledger


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", default=os.environ.get("VIDEO"), help="MP4 with speech approved for AWS")
    args = parser.parse_args()
    if not args.video or not Path(args.video).is_file():
        parser.error("Choose a permitted clip with make live VIDEO=/path/to/video.mp4")
    try:
        ledger = check(Path(args.video).resolve())
    except (CheckFailed, media.MediaError, bedrock.BudgetExceeded) as exc:
        parser.exit(1, f"Check stopped. {exc}\n")
    except Exception as exc:
        parser.exit(1, f"Check stopped ({type(exc).__name__}). Check credentials, region and model access.\n")
    print("Amazon Bedrock responded to speech, vision and translation requests.")
    print(f"{ledger.live_calls()} uncached calls. This checks integration only.")


if __name__ == "__main__":
    main()
