"""Data contracts. Mirrored in web/src/types.ts. All times are integer milliseconds on the
source playback timeline."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Interval = tuple[int, int]


class Model(BaseModel):
    model_config = {"populate_by_name": True, "extra": "forbid"}


# ---------------------------------------------------------------- speech


class Segment(Model):
    id: str
    interval_ms: Interval
    text: str
    provider: str
    cached: bool = False


class Word(Model):
    id: str
    text: str
    start_ms: int
    end_ms: int
    timing: Literal["localised", "interpolated"]
    error_ms: int
    segment_ids: list[str]


class Utterance(Model):
    id: str
    word_ids: list[str]
    start_ms: int
    end_ms: int
    text: str
    refs: list[str] = Field(default_factory=list)  # word ids of deictic references
    alternatives: list[str] = Field(default_factory=list)  # re-transcriptions with wider context (v2)


# ---------------------------------------------------------------- vision


class FrameObs(Model):
    id: str
    ms: int
    ingredients: list[str] = Field(default_factory=list)
    utensil: str | None = None
    hand_pose: str | None = None
    action: str = "unknown"
    state: str = "unknown"
    visibility: float = 0.0
    occluded: bool = False
    ambiguity: str | None = None
    # Structured observation (engine v2). All optional: older observations simply lack them.
    object: str | None = None            # main object category and appearance, e.g. "pale yellow cylinders"
    action_modifier: str | None = None   # e.g. "diagonal", "fine", "in a thin stream"
    container: str | None = None         # e.g. "kadai", "steel bowl", "plate", "cutting board"
    transition: str | None = None        # visible change of state, e.g. "thickening", "turning golden"
    shot: int | None = None              # index of the camera shot (between scene cuts)


class VisualEvent(Model):
    id: str
    frame_ids: list[str]
    interval_ms: Interval
    best_frame_id: str
    ingredient: str | None
    action: str
    state: str
    visibility: float
    kind: Literal["state", "pour", "add", "gesture", "stir", "other"]


# ---------------------------------------------------------------- evidence and recipe


class Score(Model):
    total: float
    semantic: float
    visibility: float
    sequence: float
    proximity: float
    margin: float


class Quantity(Model):
    text: str | None = None
    value: float | None = None
    unit: str | None = None
    grams: float | None = None
    source: Literal["spoken", "family", "unknown"] = "unknown"
    derivation: str | None = None


class Conflict(Model):
    kind: Literal["ingredient", "action", "order", "omission"]  # omission: seen going in, never mentioned
    speech: str
    vision: str


class Confirmation(Model):
    status: Literal["none", "family_confirmed", "family_corrected"] = "none"
    value: str | None = None
    at: str | None = None


class SpeechEvidence(Model):
    quote: str
    meaning: str | None = None
    word_ids: list[str]
    interval_ms: Interval
    ref_word: str | None = None       # the pointing word ("ऐसी", "इतना") the step hinges on
    ref_ms: Interval | None = None    # its localised interval; offsets are measured from here


class VisualEvidence(Model):
    frame_ids: list[str]
    interval_ms: Interval
    best_frame_id: str
    cue: str | None = None


class Channel(Model):
    """One independent line of evidence for a candidate moment (engine v2)."""
    name: str
    weight: float
    value: float | None          # None: no evidence either way (not counted against)
    penalty: float = 0.0         # explicit conflicting evidence
    note: str = ""


class Candidate(Model):
    frame_ids: list[str]
    interval_ms: Interval
    best_frame_id: str
    shot: int | None = None
    support: float                # weighted mean of available channels
    coverage: float               # share of channel weight that had evidence
    total: float
    channels: list[Channel] = Field(default_factory=list)
    search: str = "narrow"        # narrow | expanded | wide


class Verification(Model):
    """Second-pass check of candidate moments against the instruction. Never edits observations."""
    model: str
    choice: int | None            # index into Evidence.candidates, None = none of them
    frame_ids: list[str] = Field(default_factory=list)
    reason: str = ""
    cached: bool = False


Level = Literal["verified", "suggested", "unresolved"]


class Boundary(Model):
    frame_id: str
    ms: int
    action: str


class Evidence(Model):
    boundary: Boundary | None = None
    id: str
    speech: SpeechEvidence | None
    visual: VisualEvidence | None
    same_time_frame_id: str | None = None  # the naive answer: frame nearest the spoken reference
    offset_ms: int | None  # visual.start − speech.start; negative = shown before said
    quantity: Quantity = Field(default_factory=Quantity)
    score: Score | None = None
    uncertainty: list[str] = Field(default_factory=list)
    conflicts: list[Conflict] = Field(default_factory=list)
    confirmation: Confirmation = Field(default_factory=Confirmation)
    reason: str = ""
    # Engine v2
    level: Level | None = None                 # final, after any verification
    level_before_verify: Level | None = None   # from the independent observations alone
    candidates: list[Candidate] = Field(default_factory=list)  # ranked, at most three
    verification: Verification | None = None
    claim: Literal["ingredient", "action"] | None = None  # what the step's correctness hinges on


StepStatus = Literal["linked", "suggested", "speech_only", "needs_confirmation", "conflict"]


class Clips(Model):
    see_ms: Interval | None = None
    hear_ms: Interval | None = None


class Step(Model):
    index: int
    action: str
    subject: str | None = None  # what to look at: the carrots in "jab gajar aisi ho jaaye"
    evidence_id: str
    status: StepStatus
    reason: str
    clips: Clips


class Ingredient(Model):
    name: str
    quantity: Quantity
    evidence_ids: list[str]


class Question(Model):
    id: str
    evidence_id: str
    kind: Literal["cue", "quantity", "conflict", "choose", "omission"]
    text_en: str
    text_hi: str
    frame_id: str | None
    clip_ms: Interval | None
    subject: str | None = None  # ingredient an amount question is about, when not the step's own
    review_frames: list[str] = Field(default_factory=list)
    options: list[str] = Field(default_factory=list)  # frame ids to choose from (kind "choose")


class Call(Model):
    stage: str
    provider: str
    model: str
    latency_ms: int
    input_tokens: int = 0
    output_tokens: int = 0
    cached: bool = False


class StageTrace(Model):
    name: str
    ms: int
    cached: bool


class Provenance(Model):
    pipeline_version: str
    media_sha256: str
    language: str
    models: dict[str, str]
    calls: list[Call] = Field(default_factory=list)
    est_cost_usd: float = 0.0
    stages: list[StageTrace] = Field(default_factory=list)
    latency_ms: int = 0


class FoodName(Model):
    """A shared food name for something said or a vision label (see api/foods.py)."""
    source: Literal["spoken", "seen"]
    text: str
    food: str
    certain: bool


class Recipe(Model):
    job_id: str
    title: str | None
    excerpt: bool
    duration_ms: int
    steps: list[Step]
    evidence: list[Evidence]
    ingredients: list[Ingredient]
    questions: list[Question]
    utterances: list[Utterance]
    words: list[Word]
    frames: list[FrameObs]
    provenance: Provenance
    notes: list[str] = Field(default_factory=list)  # whole-video problems (no speech, partial vision)
    foods: list[FoodName] = Field(default_factory=list)  # open-vocabulary names used for matching
