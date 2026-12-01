"""First-cut protocol. Public requests select server records, never trusted provenance."""

import unicodedata
from typing import Annotated, Literal, Protocol

from pydantic import Field, field_validator

from ..analysis.contracts import AnalysisBundle, CanonicalTranscript, Digest, Interval
from ..edit_contract import AddCaption
from ..timeline import ID, Audio, Frame, Gain, Music, Positive, Wire

Duration = Annotated[int, Field(ge=1, le=900)]


class Preferences(Wire):
    duration_frames: Duration = 360
    reference_id: ID | None = None
    blend: bool = False
    pace: Literal["reference", "faster", "slower"] = "reference"
    preferred_hold_frames: Duration | None = Field(default=None, exclude_if=lambda value: value is None)
    include_music: bool = False
    music_offset: Frame = 0
    music_gain: Gain = 300
    align_pulses: bool = False
    source_audio: Literal["retain", "mute"] = "retain"
    source_gain: Gain = 1000
    caption: Annotated[str, Field(max_length=640)] = ""
    creative_brief: Annotated[str, Field(max_length=1000)] = ""

    @field_validator("caption")
    @classmethod
    def caption_text(cls, v):
        v = unicodedata.normalize("NFC", v)
        if v and (not v.strip() or len(v) > 160):
            raise ValueError("caption needs 1–160 NFC characters")
        return v


class Generate(Wire):
    analysis_id: ID
    bundle_id: Digest
    base_revision: Positive
    preferences: Preferences


class Pick(Interval):
    asset_id: ID
    candidate_id: ID


class Decision(Pick):
    id: ID
    start: Frame
    end: Positive
    audio: Audio
    evidence_ids: list[ID]
    reason: str


class Proposal(Wire):
    contract_version: Literal[1] = 1
    proposal_id: ID
    workspace_id: ID
    project_id: ID
    analysis_id: ID
    bundle_id: Digest
    profile_id: Digest
    pipeline: str
    base_revision: Positive
    preferences: Preferences
    analysis_brief: str
    planner: Literal["deterministic", "mock_assisted"]
    actual_frames: Duration
    available_frames: Positive
    decisions: Annotated[list[Decision], Field(min_length=1, max_length=64)]
    music: Music | None
    caption: AddCaption | None
    aligned_cuts: int | None
    warnings: list[str]
    unsupported: list[str]


class Suggestion(Pick):
    evidence_ids: Annotated[list[ID], Field(min_length=1, max_length=8)]
    explanation: Literal["preferred_order", "pacing_fit", "audio_activity", "visual_similarity"]
    narrative_role: Literal["opening", "body", "closing"] | None = None


class EditorialIntent(Wire):
    ordered: Annotated[list[Suggestion], Field(min_length=1, max_length=32)]
    caption: Annotated[str, Field(max_length=160)] | None = None
    source_audio: Literal["retain", "mute"] | None = None


class IntentProvider(Protocol):
    def suggest(self, bundle: AnalysisBundle, preferences: Preferences) -> EditorialIntent: ...


class FixtureIntent:
    def suggest(self, bundle, preferences):
        c = bundle.sources[-1].candidates[-1]
        return EditorialIntent(
            ordered=[
                Suggestion(
                    asset_id=c.asset_id,
                    candidate_id=c.id,
                    src_in=c.src_in,
                    src_out=c.src_out,
                    evidence_ids=c.evidence_ids[:1],
                    explanation="preferred_order",
                )
            ]
        )


def supported_word_spans(transcript: CanonicalTranscript | None):
    if transcript is None or transcript.origin != "model_inferred":
        return []
    return [(w.src_in, w.src_out) for s in transcript.segments for w in s.words or []]
