"""Cooking instructions from speech, without requiring pointing words (engine v2).

Every utterance that states an action, a state ("ready", "thick") or points at something becomes
an instruction. Pointing words ("aise", "itna", "ye") are used when present, never required, so an
instruction survives a transcript that dropped them. Entities are resolved through compound nouns
("chilli wali gravy" -> gravy) and pronouns ("ise", "isko" -> the last thing named).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import lexicon, lexicon2
from .schema import Utterance, Word
from .speech import norm, tokens

CONTEXT_MS = 20_000          # how far back a pronoun may refer
NEXT_ACTION_GAP_MS = 3_000   # "ready." + "now add X": the next sentence may carry the action
NEXT_WORDS = {norm(w) for w in ("अब", "फिर", "तब", "ab", "phir", "tab", "now", "then")}
OBJECT_MARKERS = {norm(w) for w in ("को", "ko")}
PARTICIPLE = {norm(w) for w in ("हुए", "हुआ", "हुई", "hue", "huye", "hua", "hui")}
CONDITIONAL = {norm(w) for w in ("अगर", "यदि", "agar", "if")}
RECIPE_WORDS = {norm(w) for w in ("रेसिपी", "रेसिपीज़", "रेसिपीज", "विधि", "recipe", "recipes")}
PLACE_MARKERS = {norm(w) for w in ("में", "मे", "पर", "पे", "mein", "me", "par", "pe")}


@dataclass
class Instruction:
    id: str
    utterance_id: str
    quote: str
    word_ids: list[str]
    speech_ms: tuple[int, int]
    ref_ms: int                          # the moment the words point from
    ref_word_id: str | None
    pointer: str | None                  # "state" (aise), "amount" (itna/thoda), "deictic" (ye X), None
    action: str | None                   # spoken action kind
    modifiers: list[str] = field(default_factory=list)
    entity: str | None = None            # what it is about, after resolution
    entity_source: str = "none"          # said | pronoun | none
    states: set[str] = field(default_factory=set)
    places: set[str] = field(default_factory=set)
    anchor_action: str | None = None     # "ready, now add X": the action that follows the state
    anchor_entity: str | None = None
    claim: str = "action"                # "ingredient" when correctness hinges on the food's identity
    reading: str = "primary"             # or "alternative" when a re-transcription supplied a cue
    negated: bool = False


def _features(raw: list[str]) -> dict:
    norms = [norm(t) for t in raw]
    acts = []
    for i, t in enumerate(raw):
        k = lexicon2.action_of(t)
        if k and not any(n in lexicon.NEGATIONS for n in norms[i + 1:i + 4]) \
                and not any(n in PARTICIPLE for n in norms[i + 1:i + 3]):  # "fry kiye hue": an adjective
            acts.append((i, k))
    negated = any(lexicon2.action_of(t) for t in raw) and not acts and any(n in lexicon.NEGATIONS for n in norms)
    state_ref = next((i for i, n in enumerate(norms) if n in lexicon.STATE_REFS), None)
    amount_ref = next((i for i, n in enumerate(norms) if n in lexicon.AMOUNT_REFS), None)
    ents = lexicon2.entities(raw)
    deictic = None
    for d, n in enumerate(norms):
        if n in lexicon2.DEICTIC:
            linkers = lexicon2.LINKERS_WALI + lexicon2.LINKERS_KA
            e = next((e for e in ents if 0 < e.index - d <= 4 and all(
                norms[k] in lexicon2.REL or norms[k] in linkers or lexicon2.prepared_of(raw[k])
                or lexicon.ingredient_of(raw[k]) or (k + 1 < len(norms) and norms[k + 1] in linkers)
                for k in range(d + 1, e.index))), None)
            if e is not None:
                deictic = (d, e)
                break
    return {
        "norms": norms, "acts": acts, "negated": negated, "state_ref": state_ref, "amount_ref": amount_ref,
        "ents": ents, "deictic": deictic,
        "mods": sorted({m for t in raw if (m := lexicon2.modifier_of(t))}),
        "states": {s for t in raw if (s := lexicon2.state_of(t))},
        "places": {p for t in raw if (p := lexicon2.place_of_token(t))},
        "pronoun": next((i for i, n in enumerate(norms) if n in lexicon2.PRONOUN_OBJ), None),
    }


_NEGATION = {norm(x) for x in lexicon.NEGATIONS} | {"nhi", "don’t", "dont"}
# "ना" / "न" is also the tag particle ("है ना?", "देखा ना"). It negates only directly before a verb.
_PARTICLE_NEG = {norm(x) for x in ("ना", "न", "na")}
_DAAL = {"daalna", "dalna", "daalo", "dalo", "daalein", "daalen"}


def _negates(raw: list[str], forms: list[str]) -> bool:
    for i, f in enumerate(forms):
        if f in _NEGATION:
            return True
        if f in _PARTICLE_NEG and i + 1 < len(raw) and (lexicon2.action_of(raw[i + 1]) or forms[i + 1] in _DAAL):
            return True
    return False


def _needs_wording_check(u: Utterance) -> bool:
    """A prohibition or a compound negative condition needs a human reading.

    Keep the entire line intact. Inferring scope from just the nearest verb
    can turn "don't add milk" or "not until X" into an instruction to add it.
    """
    for text in (u.text, *u.alternatives):
        raw = tokens(text)
        seq = [norm(t) for t in raw]
        forms = set(seq)
        if _negates(raw, seq) and (any(lexicon2.action_of(t) for t in raw)
                                   or forms & _DAAL
                                  or forms & (lexicon.AMOUNT_REFS | lexicon.STATE_REFS)):
            return True
    return False


def extract(utts: list[Utterance], words: list[Word], *, guard_negation: bool = False,
            skip_intro: bool = False) -> list[Instruction]:
    by_id = {w.id: w for w in words}
    out: list[Instruction] = []
    recent: list[tuple[int, str]] = []   # (ms, entity) most recent last
    for n, u in enumerate(utts):
        toks = [by_id[i] for i in u.word_ids]
        raw = [w.text for w in toks]
        if guard_negation and _needs_wording_check(u):
            out.append(Instruction(
                id=f"i{len(out):02d}", utterance_id=u.id, quote=u.text, word_ids=list(u.word_ids),
                speech_ms=(u.start_ms, u.end_ms), ref_ms=u.start_ms, ref_word_id=None,
                pointer=None, action=None, negated=True))
            recent.clear()
            continue
        f = _features(raw)
        reading = "primary"
        # A re-transcription with more context may hold the pointing word or the object the
        # primary reading dropped. Its words have no timings, so the moment stays the utterance's.
        alt_f = None
        for alt in u.alternatives:
            af = _features(tokens(alt))
            useful = ((f["state_ref"] is None and af["state_ref"] is not None)
                      or (f["amount_ref"] is None and af["amount_ref"] is not None)
                      or (not f["mods"] and af["mods"]))
            if useful and (not f["acts"] or {k for _, k in af["acts"]} & {k for _, k in f["acts"]}):
                alt_f, reading = af, "alternative"
                break
        if f["negated"]:
            recent += [(u.start_ms, e.name) for e in f["ents"]]
            continue
        acts = f["acts"]
        states, mods, places = set(f["states"]), list(f["mods"]), set(f["places"])
        pointer, ref_i = None, None
        if f["state_ref"] is not None:
            pointer, ref_i = "state", f["state_ref"]
        elif f["amount_ref"] is not None:
            pointer, ref_i = "amount", f["amount_ref"]
        elif f["deictic"] is not None:
            pointer, ref_i = "deictic", f["deictic"][0]
        if alt_f is not None:
            if pointer is None:
                pointer = "state" if alt_f["state_ref"] is not None else "amount" if alt_f["amount_ref"] is not None else None
                ref_i = acts[0][0] if acts else 0  # the alternative has no timings: point from the primary words
            mods = sorted(set(mods) | set(alt_f["mods"]))
            states |= alt_f["states"]
        conditional = any(n in CONDITIONAL for n in f["norms"][:4])
        # "today I'll share a crispy chilli baby corn recipe" names the dish; it is not a step
        intro = skip_intro and not acts and any(n in RECIPE_WORDS for n in f["norms"])
        if intro or (not acts and pointer is None and (not states or conditional)):  # "if it isn't coating well..." is not a step
            recent += [(u.start_ms, e.name) for e in f["ents"]]
            continue

        # What it is about
        ents = f["ents"]
        entity, source = None, "none"
        # A noun followed by "mein/se/par" is a place or means ("paani mein", "dhaniya se" is kept:
        # "se" after a food is "with it"), not the object.
        objs = [e for e in ents if not (e.index + 1 < len(f["norms"]) and f["norms"][e.index + 1] in PLACE_MARKERS)]
        marked = [e for e in objs if e.index + 1 < len(f["norms"]) and f["norms"][e.index + 1] in OBJECT_MARKERS]
        if f["deictic"] is not None:
            entity, source = f["deictic"][1].name, "said"
        elif pointer == "state" and ents:
            before = [e for e in ents if e.index < ref_i]
            entity, source = (before[-1] if before else ents[0]).name, "said"
        elif pointer == "amount" and ents:
            after = [e for e in ents if e.index > ref_i]
            entity, source = (after or ents)[0].name, "said"
        elif acts and (marked or objs):
            before = [e for e in (marked or objs) if e.index < acts[0][0]]
            entity, source = (before[-1] if before else (marked or objs)[0]).name, "said"
        elif ents:
            entity, source = ents[0].name, "said"
        if entity is None and alt_f is not None and alt_f["ents"]:
            entity, source = alt_f["ents"][0].name, "said"
        if entity is None and (f["pronoun"] is not None or pointer or acts):
            prev = [e for ms, e in recent if u.start_ms - ms <= CONTEXT_MS]
            if prev:
                entity, source = prev[-1], "pronoun"

        action = acts[0][1] if acts else None
        anchor_action = anchor_entity = None
        # "X ready hai, ab ise/Y daalo": a state followed by an addition
        if (pointer in ("state", "deictic") or "ready" in states) and acts:
            first_state = min(i for i in [ref_i, *(i for i, t in enumerate(raw) if lexicon2.state_of(t))] if i is not None)
            later = [(i, k) for i, k in acts if i > first_state and k in ("add", "pour")]
            if later:
                ai, anchor_action = later[0]
                objs = [e for e in ents if first_state < e.index < ai and e.name != entity]
                anchor_entity = objs[-1].name if objs else (entity if f["pronoun"] is not None else None)
                action = None
        elif (pointer in ("state", "deictic") or "ready" in states) and not acts and n + 1 < len(utts):
            nxt = utts[n + 1]
            if nxt.start_ms - u.end_ms <= NEXT_ACTION_GAP_MS and not (guard_negation and _needs_wording_check(nxt)):
                nf = _features([by_id[i].text for i in nxt.word_ids])
                adds = [(i, k) for i, k in nf["acts"] if k in ("add", "pour")]
                if adds and any(x in NEXT_WORDS for x in nf["norms"][:2]):
                    anchor_action = adds[0][1]
                    objs = [e for e in nf["ents"] if e.index < adds[0][0]]
                    anchor_entity = objs[-1].name if objs else None
        if pointer == "amount" and action is None:
            action = "add"

        if ref_i is not None and reading == "primary":
            ref_w = toks[ref_i]
        elif acts:
            ref_w = toks[acts[0][0]]
        else:
            ref_w = None
        ref_ms = ref_w.start_ms if ref_w is not None else (u.start_ms + u.end_ms) // 2 if reading == "alternative" else u.start_ms
        # The food's identity is the claim when the step is "this much X", or about a named food
        # with nothing else (no manner, no distinct action) to recognise it by.
        claim = "ingredient" if (pointer == "amount" and source == "said" and entity
                                 and not lexicon2.prepared_of(entity)) else "action"
        out.append(Instruction(
            id=f"i{len(out):02d}", utterance_id=u.id, quote=u.text, word_ids=list(u.word_ids),
            speech_ms=(u.start_ms, u.end_ms), ref_ms=ref_ms, ref_word_id=ref_w.id if ref_w is not None and ref_i is not None and reading == "primary" else None,
            pointer=pointer, action=action, modifiers=mods, entity=entity, entity_source=source, states=states,
            places=places, anchor_action=anchor_action, anchor_entity=anchor_entity, claim=claim, reading=reading))
        recent += [(u.start_ms, e.name) for e in ents]
        if entity and source == "pronoun":
            recent.append((u.start_ms, entity))
    return out
