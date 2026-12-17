"""Literal English renderings of what the cook said, for the evidence viewer.

Display only: alignment and quantities never read this text. Unknown ids are discarded; a failed
call leaves meanings empty rather than failing the job.
"""

from __future__ import annotations

import json
import re

from . import bedrock
from .schema import Utterance

SYSTEM = """Translate each Hindi/Hinglish line from a home cooking video into plain English.
Be literal. Keep pointing words as they are meant in the video: "aisi/aisa" -> "like this",
"itna" -> "this much", "thoda sa" -> "a little". Do not add amounts, steps or advice.
Return JSON only: {"items":[{"id":"<id>","en":"<English>"}]} using only the supplied ids."""


def translate(utts: list[Utterance], ledger: bedrock.Ledger) -> dict[str, str]:
    if not utts:
        return {}
    lines = "\n".join(f"{u.id}: {u.text}" for u in utts)
    parts = ["meaning-v1", lines]
    try:
        text = bedrock.converse_json(bedrock.TEXT_MODEL, SYSTEM, [{"text": lines}], ledger, "meaning", parts, 1200)
        m = re.search(r"\{.*\}", text, re.S)
        items = json.loads(m.group(0) if m else text)["items"]
        ids = {u.id for u in utts}
        out = {i["id"]: str(i["en"]).strip()[:300] for i in items if i.get("id") in ids and i.get("en")}
        bedrock.remember(bedrock.TEXT_MODEL, SYSTEM, parts, text)
        return out
    except bedrock.BudgetExceeded:
        raise
    except Exception:  # noqa: BLE001 - display-only; never fail the recipe over it
        return {}
