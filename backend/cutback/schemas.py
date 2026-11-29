"""The JSON contracts between pipeline steps (and the frontend).

style_profile.json  <- step 1  (StyleProfile)
clip_analysis.json  <- step 2  (list[ClipInfo])
edit_plan.json      <- step 3  (EditPlan)

Fields from the original build plan are kept as-is; everything else is additive.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

JobStatus = Literal["queued", "learning", "analyzing", "planning", "rendering", "voicing", "done", "error"]


# ---------- Step 1: style profile ----------
class CaptionStyle(BaseModel):
    style: str = Field(description="e.g. 'short bold', 'lowercase subtitle', 'none'")
    position: Literal["top", "center", "bottom"] = "center"
    per_10s: float = Field(ge=0, description="Captions shown per 10 seconds")


class ReferenceStats(BaseModel):
    name: str
    duration_sec: float
    shots: int
    avg_shot_sec: float
    cuts_per_10s: float
    bpm: float | None = None
    cuts_on_beat_pct: float | None = None


class StyleProfile(BaseModel):
    avg_shot_sec: float
    cuts_per_10s: float
    bpm: float | None = None
    cuts_on_beat_pct: float | None = None
    hook: str
    captions: CaptionStyle
    summary: str
    # additive
    avg_duration_sec: float = 0
    bpm_source: Literal["reference_audio", "music_track", "unknown"] = "reference_audio"
    per_reference: list[ReferenceStats] = []


# ---------- Step 2: clip analysis ----------
class ClipInfo(BaseModel):
    clip: str
    duration_sec: float
    description: str
    best_moment: tuple[float, float]
    hook_score: int = Field(ge=1, le=10)
    quality: str


# ---------- Step 3: edit plan ----------
class Segment(BaseModel):
    order: int
    clip: str
    in_: float = Field(alias="in")
    out: float
    on_beat: int = Field(description="Index of the music beat this segment starts on")
    reason: str
    # additive
    timeline_start: float = 0
    beats: int = 1

    model_config = {"populate_by_name": True}


class Caption(BaseModel):
    text: str
    start: float
    end: float


class StyleCheck(BaseModel):
    label: str
    reference: str
    output: str
    passed: bool = Field(alias="pass")

    model_config = {"populate_by_name": True}


class StyleMatch(BaseModel):
    avg_shot_sec: float
    cuts_on_beat_pct: float
    checks: list[StyleCheck] = []


class EditPlan(BaseModel):
    music: str | None = None
    bpm: float
    music_offset: float = Field(0, description="Seconds into the track where beat 0 sits")
    total_sec: float
    segments: list[Segment]
    captions: list[Caption] = []
    caption_style: CaptionStyle | None = None
    style_match: StyleMatch
    planner: Literal["gemini", "heuristic", "mock"] = "gemini"


# ---------- What the model returns for step 3 (before code snaps it to beats) ----------
class DraftSegment(BaseModel):
    clip: str = Field(description="Exact clip filename from the clip analysis")
    in_sec: float = Field(description="Where to start inside the clip, in seconds")
    beats: int = Field(description="Segment length in music beats (1-8)")
    reason: str = Field(description="One sentence tying this cut to the style profile")


class DraftCaption(BaseModel):
    text: str = Field(description="Caption text, matching the reference caption style")
    at_segment: int = Field(description="0-based index of the segment where it appears")
    span_segments: int = Field(description="How many segments it stays on screen (1-4)")


class EditPlanDraft(BaseModel):
    segments: list[DraftSegment]
    captions: list[DraftCaption]


# ---------- Step 5: voiceover ----------
class VoiceoverDraft(BaseModel):
    """What Gemini returns for the voiceover script."""
    script: str = Field(description="The full spoken voiceover, plain English, no hashtags, emojis or stage directions")
    tone: str = Field(description="2-4 words describing the delivery, e.g. 'upbeat, conversational'")


class Voiceover(BaseModel):
    status: Literal["ok", "skipped"]
    script: str = ""
    tone: str = ""
    words: int = 0
    word_budget: int = 0
    language: str = "en-IN"
    provider: Literal["sarvam", "macos-say", "none"] = "none"
    model: str = ""
    speaker: str = ""
    pace: float = 1.0
    duration_sec: float = 0
    start_sec: float = 0
    note: str = ""


# ---------- API ----------
class JobCreated(BaseModel):
    job_id: str


class JobView(BaseModel):
    job_id: str
    status: JobStatus
    error: str | None = None
    warnings: list[str] = []
    source_job: str | None = None
    timings: dict[str, float] = {}
    refs: list[str] = []
    clips: list[str] = []
    style_profile: StyleProfile | None = None
    clip_analysis: list[ClipInfo] | None = None
    edit_plan: EditPlan | None = None
    voiceover: Voiceover | None = None
    video_url: str | None = None
    voiced_video_url: str | None = None
    music_video_url: str | None = None
