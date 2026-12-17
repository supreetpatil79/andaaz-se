"""Speech timeline from a continuous audio track.

The speech model returns text only. Every time on this timeline comes from the audio signal:
voice-activity regions, the source interval of each overlapping segment, and overlapping
bisection to localise reference words. Model-written timestamps are never used.
"""

from __future__ import annotations

import re
import tempfile
import unicodedata
from difflib import SequenceMatcher
from dataclasses import dataclass
from pathlib import Path

from . import bedrock, media
from .schema import Segment, Utterance, Word

PAD_MS = 300
JOIN_GAP_MS = 300
MAX_SEG_MS = 6000
OVERLAP_MS = 1500
LOCALISE_MIN_MS = 1200
LOCALISE_DEPTH = 3
LOCALISE_SHARE = 0.6

PROMPT = ("Transcribe this audio verbatim. It is someone cooking and talking, usually in Hindi or "
          "Hinglish. Write Hindi words in Devanagari and English words in Latin script. Do not "
          "translate, summarise, correct or add anything. Output only the transcript. If there is "
          "no speech, output nothing.")

# Deictic references whose meaning lives in the video ("like this", "this much", "a little").
_REFERENCE_RAW = {
    "ऐसा", "ऐसी", "ऐसे", "इतना", "इतनी", "इतने", "थोड़ा", "थोड़ी", "थोड़े", "यह", "ये",
    "aisa", "aisi", "aise", "itna", "itni", "itne", "thoda", "thodi", "thode",
}
_PUNCT = re.compile(r"^[\s.,!?;:।॥\"'()\-–—…]+$")


def norm(token: str) -> str:
    t = unicodedata.normalize("NFC", token).casefold()
    t = t.replace("़", "")  # nukta: थोड़ा vs थोडा
    return re.sub(r"[.,!?;:।॥\"'()\-–—…]", "", t)


# ---------------------------------------------------------------- planning (pure)


def plan_segments(regions: list[tuple[int, int]], duration_ms: int) -> list[tuple[int, int]]:
    """Pad and join voice regions, then split long ones into overlapping windows."""
    padded = [(max(0, s - PAD_MS), min(duration_ms, e + PAD_MS)) for s, e in sorted(regions) if e > s]
    joined: list[list[int]] = []
    for s, e in padded:
        if joined and s - joined[-1][1] <= JOIN_GAP_MS:
            joined[-1][1] = max(joined[-1][1], e)
        else:
            joined.append([s, e])
    out: list[tuple[int, int]] = []
    for s, e in joined:
        if e - s <= MAX_SEG_MS:
            out.append((s, e))
            continue
        step = MAX_SEG_MS - OVERLAP_MS
        start = s
        while True:
            end = min(e, start + MAX_SEG_MS)
            out.append((start, end))
            if end >= e:
                break
            start += step
    return out


def tokens(text: str) -> list[str]:
    """Split on whitespace; punctuation-only tokens attach to the previous word."""
    out: list[str] = []
    for raw in text.split():
        if _PUNCT.match(raw) and out:
            out[-1] += raw
        elif not _PUNCT.match(raw):
            out.append(raw)
    return out


def overlap_len(a: list[str], b: list[str], max_k: int = 12) -> int:
    """Longest k such that the last k tokens of a equal the first k of b (normalised)."""
    na, nb = [norm(t) for t in a], [norm(t) for t in b]
    for k in range(min(max_k, len(na), len(nb)), 0, -1):
        if na[-k:] == nb[:k]:
            return k
    return 0


@dataclass
class _Tok:
    text: str
    seg: Segment
    idx: int  # position within its segment's token list
    n: int    # token count of its segment


def _cut_points(prev: list[str], nxt: list[str], prev_seg: Segment, seg: Segment) -> tuple[int, int]:
    """Where to stop the previous segment's tokens and start the next one's.

    1. Exact suffix/prefix overlap (cheap, common).
    2. Longest common run of >= 2 normalised tokens near the seam (the model often words the
       overlap slightly differently).
    3. Otherwise cut both at the middle of the time overlap, by interpolated position.
    """
    k = overlap_len(prev, nxt)
    if k:
        return len(prev), k
    tail, head = [norm(t) for t in prev[-15:]], [norm(t) for t in nxt[:15]]
    m = SequenceMatcher(a=tail, b=head, autojunk=False).find_longest_match(0, len(tail), 0, len(head))
    if m.size >= 2:
        return len(prev) - len(tail) + m.a, m.b
    mid = (seg.interval_ms[0] + prev_seg.interval_ms[1]) / 2
    ps, pe = prev_seg.interval_ms
    keep_prev = round(len(prev) * max(0.0, min(1.0, (mid - ps) / max(1, pe - ps))))
    ns, ne = seg.interval_ms
    skip_next = round(len(nxt) * max(0.0, min(1.0, (mid - ns) / max(1, ne - ns))))
    return keep_prev, skip_next


def merge(segments: list[Segment]) -> list[_Tok]:
    """Join segment texts so each stretch of time is represented by one segment's words."""
    pieces: list[tuple[Segment, list[str], int, int]] = []  # seg, tokens, first kept, end kept
    for seg in sorted(segments, key=lambda s: s.interval_ms[0]):
        toks = tokens(seg.text)
        start = 0
        if pieces and seg.interval_ms[0] < pieces[-1][0].interval_ms[1]:
            pseg, ptoks, pstart, _ = pieces[-1]
            keep, start = _cut_points(ptoks, toks, pseg, seg)
            pieces[-1] = (pseg, ptoks, pstart, max(pstart, keep))
        pieces.append((seg, toks, start, len(toks)))
    return [_Tok(t, seg, i, len(toks)) for seg, toks, a, b in pieces for i, t in enumerate(toks) if a <= i < b]


def interpolate(merged: list[_Tok]) -> list[Word]:
    """Times proportional to character length inside the source segment. Error = segment span."""
    words: list[Word] = []
    by_seg: dict[str, list[_Tok]] = {}
    for t in merged:
        by_seg.setdefault(t.seg.id, []).append(t)
    for seg_id, toks in by_seg.items():
        seg = toks[0].seg
        s, e = seg.interval_ms
        full = tokens(seg.text)
        weights = [max(1, len(norm(x))) for x in full]
        total = sum(weights)
        acc = [0]
        for w in weights:
            acc.append(acc[-1] + w)
        for t in toks:
            ws = s + int((e - s) * acc[t.idx] / total)
            we = s + int((e - s) * acc[t.idx + 1] / total)
            words.append(Word(id="", text=t.text, start_ms=ws, end_ms=max(we, ws + 1),
                              timing="interpolated", error_ms=e - s, segment_ids=[seg_id]))
    words.sort(key=lambda w: (w.start_ms, w.end_ms))
    for i, w in enumerate(words):
        w.id = f"w{i:04d}"
    return words


def utterances(words: list[Word], gap_ms: int = 1200) -> list[Utterance]:
    """Group words by pauses and sentence punctuation; mark reference words."""
    groups: list[list[Word]] = []
    for w in words:
        if groups:
            last = groups[-1][-1]
            ends_sentence = last.text[-1:] in {"।", ".", "?", "!"}
            gap = w.start_ms - last.end_ms
            # A short pause before a clause opener ("to", "agar", "phir", "ab") starts a new
            # instruction; without this a cook who never stops talking becomes one 20 s "sentence".
            new_clause = gap >= CLAUSE_GAP_MS and norm(w.text) in CLAUSE_OPENERS
            if gap > gap_ms or ends_sentence or new_clause:
                groups.append([w])
                continue
            groups[-1].append(w)
        else:
            groups.append([w])
    out = []
    for i, g in enumerate(groups):
        out.append(Utterance(id=f"u{i:03d}", word_ids=[w.id for w in g], start_ms=g[0].start_ms,
                             end_ms=g[-1].end_ms, text=" ".join(w.text for w in g),
                             refs=[w.id for w in g if norm(w.text) in REFERENCE_WORDS]))
    return out


REFERENCE_WORDS = {norm(w) for w in _REFERENCE_RAW}
CLAUSE_OPENERS = {norm(w) for w in ("तो", "अगर", "फिर", "अब", "to", "agar", "phir", "ab", "so", "then", "now")}
CLAUSE_GAP_MS = 500


def halves(start: int, end: int, share: float = LOCALISE_SHARE) -> tuple[tuple[int, int], tuple[int, int]]:
    span = end - start
    return (start, start + int(span * share)), (end - int(span * share), end)


# ---------------------------------------------------------------- live pipeline


class Transcriber:
    def __init__(self, wav: Path, ledger: bedrock.Ledger, workdir: Path):
        self.wav, self.ledger, self.workdir = wav, ledger, workdir

    def text(self, start_ms: int, end_ms: int, stage: str = "speech") -> str:
        with tempfile.NamedTemporaryFile(suffix=".mp3", dir=self.workdir) as f:
            media.slice_audio(self.wav, start_ms, end_ms, Path(f.name))
            return bedrock.transcribe(Path(f.name).read_bytes(), PROMPT, self.ledger, stage)

    def contains(self, start_ms: int, end_ms: int, word: str) -> bool:
        target = norm(word)
        return any(norm(t) == target for t in tokens(self.text(start_ms, end_ms, "localise")))

    def localise(self, word: str, start_ms: int, end_ms: int) -> tuple[int, int] | None:
        """Narrow the interval containing `word` by overlapping bisection. None = not confirmed."""
        lo, hi = start_ms, end_ms
        confirmed = False
        for _ in range(LOCALISE_DEPTH):
            if hi - lo <= LOCALISE_MIN_MS:
                break
            left, right = halves(lo, hi)
            in_l, in_r = self.contains(*left, word), self.contains(*right, word)
            if in_l and in_r:
                lo, hi = right[0], left[1]  # the overlap holds it
                confirmed = True
                break
            if in_l:
                lo, hi = left
            elif in_r:
                lo, hi = right
            else:
                break  # boundary cut the word in both halves; keep the parent interval
            confirmed = True
        return (lo, hi) if confirmed else None


def build_timeline(wav: Path, duration_ms: int, ledger: bedrock.Ledger, workdir: Path,
                   localise: bool = True) -> tuple[list[Segment], list[Word], list[Utterance]]:
    regions = media.speech_regions(wav, duration_ms)
    tr = Transcriber(wav, ledger, workdir)
    segments: list[Segment] = []
    for i, (s, e) in enumerate(plan_segments(regions, duration_ms)):
        n_before = len(ledger.calls)
        text = tr.text(s, e)
        cached = all(c.cached for c in ledger.calls[n_before:])
        segments.append(Segment(id=f"s{i:03d}", interval_ms=(s, e), text=text,
                                provider=bedrock.SPEECH_MODEL, cached=cached))
    words = interpolate(merge(segments))
    utts = utterances(words)
    if localise:
        by_id = {w.id: w for w in words}
        for u in utts:
            for wid in u.refs:
                w = by_id[wid]
                seg = next(sg for sg in segments if sg.id == w.segment_ids[0])
                found = tr.localise(w.text, *seg.interval_ms)
                if found:
                    w.start_ms, w.end_ms = found
                    w.timing, w.error_ms = "localised", found[1] - found[0]
    return segments, words, utts
