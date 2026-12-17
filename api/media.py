"""Media handling with ffmpeg/ffprobe. Subprocess argument arrays and timeouts only."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

MAX_BYTES = 60 * 1024 * 1024
MAX_DURATION_MS = 90_000
VIDEO_CODECS = {"h264", "hevc", "vp9", "av1", "mpeg4"}
AUDIO_CODECS = {"aac", "mp3", "opus", "vorbis", "pcm_s16le", "alac"}


class MediaError(ValueError):
    """User-facing media problem; message is safe to show."""


@dataclass(frozen=True)
class Probe:
    duration_ms: int
    width: int
    height: int
    video_codec: str
    audio_codec: str
    fps: float


def _run(args: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def probe(path: Path) -> Probe:
    if path.stat().st_size > MAX_BYTES:
        raise MediaError("The video is larger than 60 MB.")
    out = _run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)], 30)
    if out.returncode != 0:
        raise MediaError("This file is not a readable video.")
    data = json.loads(out.stdout or "{}")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not video:
        raise MediaError("The file has no video stream.")
    if not audio:
        raise MediaError("The video has no sound. Her words are needed to find what she meant.")
    if video.get("codec_name") not in VIDEO_CODECS:
        raise MediaError(f"Unsupported video codec: {video.get('codec_name')}.")
    if audio.get("codec_name") not in AUDIO_CODECS:
        raise MediaError(f"Unsupported audio codec: {audio.get('codec_name')}.")
    try:
        duration_ms = int(float(data["format"]["duration"]) * 1000)
    except (KeyError, ValueError):
        raise MediaError("Could not read the video's length.")
    if duration_ms <= 0:
        raise MediaError("The video is empty.")
    if duration_ms > MAX_DURATION_MS:
        raise MediaError("Keep the video under 90 seconds for this prototype.")
    num, _, den = (video.get("avg_frame_rate") or "0/1").partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0.0
    return Probe(duration_ms, int(video.get("width", 0)), int(video.get("height", 0)),
                 video["codec_name"], audio["codec_name"], round(fps, 3))


def extract_audio(video: Path, out: Path) -> Path:
    """One continuous 16 kHz mono WAV on the source timeline (no trimming, no resync)."""
    res = _run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-map", "0:a:0", "-vn",
                "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(out)], 120)
    if res.returncode != 0:
        raise MediaError("Could not extract the audio track.")
    return out


def slice_audio(wav: Path, start_ms: int, end_ms: int, out: Path) -> Path:
    """Sample-accurate slice of the continuous WAV, encoded as mp3 for the speech model."""
    res = _run(["ffmpeg", "-y", "-v", "error", "-i", str(wav), "-ss", f"{start_ms / 1000:.3f}",
                "-to", f"{end_ms / 1000:.3f}", "-c:a", "libmp3lame", "-b:a", "64k", str(out)], 60)
    if res.returncode != 0:
        raise MediaError("Could not slice the audio.")
    return out


_SIL_START = re.compile(r"silence_start: (-?[\d.]+)")
_SIL_END = re.compile(r"silence_end: ([\d.]+)")


def speech_regions(wav: Path, duration_ms: int, noise_db: int = -32, min_silence_s: float = 0.35,
                   min_speech_ms: int = 250) -> list[tuple[int, int]]:
    """Deterministic voice-activity regions from the signal (ffmpeg silencedetect)."""
    res = _run(["ffmpeg", "-v", "info", "-i", str(wav), "-af",
                f"silencedetect=noise={noise_db}dB:d={min_silence_s}", "-f", "null", "-"], 60)
    silences: list[tuple[int, int]] = []
    start = None
    for line in res.stderr.splitlines():
        if (m := _SIL_START.search(line)):
            start = max(0, int(float(m.group(1)) * 1000))
        elif (m := _SIL_END.search(line)) and start is not None:
            silences.append((start, int(float(m.group(1)) * 1000)))
            start = None
    if start is not None:
        silences.append((start, duration_ms))
    regions, cursor = [], 0
    for s, e in silences:
        if s - cursor >= min_speech_ms:
            regions.append((cursor, s))
        cursor = max(cursor, e)
    if duration_ms - cursor >= min_speech_ms:
        regions.append((cursor, duration_ms))
    return regions


def extract_frame(video: Path, ms: int, out: Path, width: int = 640) -> Path:
    res = _run(["ffmpeg", "-y", "-v", "error", "-ss", f"{ms / 1000:.3f}", "-i", str(video),
                "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "4", str(out)], 30)
    if res.returncode != 0 or not out.exists():
        raise MediaError(f"Could not read the frame at {ms} ms.")
    return out


def scene_changes(video: Path, threshold: float = 0.12) -> list[int]:
    """Times (ms) of visible change, used to densify frame sampling."""
    res = _run(["ffmpeg", "-v", "info", "-i", str(video), "-vf",
                f"select='gt(scene,{threshold})',showinfo", "-f", "null", "-"], 120)
    return [int(float(m.group(1)) * 1000) for m in re.finditer(r"pts_time:([\d.]+)", res.stderr)]
