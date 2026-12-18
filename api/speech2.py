"""Second readings of doubtful speech (engine v2).

Voxtral sometimes drops short words ("aise", "ye", "isko") or swaps a word for a likelier one.
For a few doubtful utterances the audio is transcribed again with four seconds of context either
side. The original transcript is never changed: the new text is kept as an alternative reading,
and the instruction extractor may use it only for a pointing word, a manner or an object the
primary reading lacks.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from . import bedrock, lexicon2, media
from .schema import Utterance, Word
from .speech import PROMPT, norm, tokens

MAX_RETRIES = 6
CONTEXT_MS = 4_000


def doubtful(utts: list[Utterance], words: list[Word]) -> list[str]:
    """Utterance ids worth a second reading, most doubtful first."""
    by_id = {w.id: w for w in words}
    counts: dict[str, int] = {}
    for u in utts:
        for e in lexicon2.entities(tokens(u.text)):
            counts[e.name] = counts.get(e.name, 0) + 1
    scored = []
    for u in utts:
        raw = [by_id[i].text for i in u.word_ids]
        norms = [norm(t) for t in raw]
        acts = [t for t in raw if lexicon2.action_of(t)]
        ents = lexicon2.entities(raw)
        has_pron = any(n in lexicon2.PRONOUN_OBJ or n in lexicon2.DEICTIC for n in norms)
        why = 0
        if acts and not ents and not has_pron:
            why += 2                      # an action on nothing: the object was probably dropped
        if u.end_ms - u.start_ms < 1_500 and raw:
            why += 1                      # a fragment
        if acts and any(counts.get(e.name, 0) == 1 for e in ents):
            why += 1                      # a food named once in the whole video: maybe misheard
        if why:
            scored.append((-why, u.start_ms, u.id))
    return [uid for _, _, uid in sorted(scored)[:MAX_RETRIES]]


def second_readings(utts: list[Utterance], words: list[Word], wav: Path, duration_ms: int,
                    ledger: bedrock.Ledger) -> dict[str, str]:
    out: dict[str, str] = {}
    by = {u.id: u for u in utts}
    for uid in doubtful(utts, words):
        u = by[uid]
        lo, hi = max(0, u.start_ms - CONTEXT_MS), min(duration_ms, u.end_ms + CONTEXT_MS)
        with tempfile.NamedTemporaryFile(suffix=".mp3") as f:
            media.slice_audio(wav, lo, hi, Path(f.name))
            text = bedrock.transcribe(Path(f.name).read_bytes(), PROMPT, ledger, "speech_alt").strip()
        if text and text != u.text:
            out[uid] = text
    return out
