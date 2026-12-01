"""CP3-A public data contracts. Times are half-open on the verified 30 fps clock."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from ..timeline import ID, Frame, MediaRef, Positive, Stamp, Wire

VERSION = "conform-analysis/3"
POLICY = "pool-shots-weight-rate-by-duration/1"
MAX_FRAMES = 1800
MAX_TOTAL = 5400
Origin = Literal["measured", "model_inferred", "heuristic", "mocked", "unknown"]
Number = Annotated[float, Field(allow_inf_nan=False)]
Confidence = Annotated[Number, Field(ge=0, le=1)]
Digest = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
Text = Annotated[str, Field(min_length=1, max_length=1000)]


class Selection(Wire):
    references: Annotated[list[ID], Field(min_length=1, max_length=3)]
    sources: Annotated[list[ID], Field(min_length=1, max_length=8)]
    music: ID | None = None
    rights_confirmed: bool
    creative_brief: Annotated[str, Field(max_length=1000)] = ""
    scene_threshold: Annotated[int, Field(ge=12, le=100)] = 40
    speech_provider: Literal["none", "fixture"] = "none"
    semantic_provider: Literal["none", "fixture"] = "none"

    @model_validator(mode="after")
    def roles(self) -> Self:
        ids = self.references + self.sources + ([self.music] if self.music else [])
        if len(ids) != len(set(ids)) or not self.rights_confirmed:
            raise ValueError("Select distinct registered assets and confirm analysis rights")
        return self


class Interval(Wire):
    src_in: Frame
    src_out: Positive

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.src_in >= self.src_out:
            raise ValueError("empty interval")
        return self


class TimedText(Interval):
    text: Text
    start_ms: Annotated[int, Field(ge=0)]
    end_ms: Annotated[int, Field(gt=0)]
    confidence: Confidence | None = None

    @model_validator(mode="after")
    def converted(self) -> Self:
        if self.end_ms <= self.start_ms or self.src_in != self.start_ms * 30 // 1000:
            raise ValueError("invalid original or converted timestamp")
        return self


class SpeechSegment(TimedText):
    language: str | None = None
    speaker: str | None = None
    words: list[TimedText] | None = None


class CanonicalTranscript(Wire):
    schema_version: Literal[1] = 1
    asset_id: ID
    frame_count: Positive
    provider: ID
    model: str | None = None
    origin: Literal["mocked", "model_inferred"]
    languages: list[str]
    segments: list[SpeechSegment]
    timing_uncertainty_ms: Number | None = Field(default=None, ge=0)
    unavailable: list[str]

    @model_validator(mode="after")
    def timing(self) -> Self:
        last = 0
        for s in self.segments:
            if s.start_ms < last:
                raise ValueError("overlapping segments")
            last = s.end_ms
            position = s.start_ms
            for word in s.words or []:
                if not position <= word.start_ms < word.end_ms <= s.end_ms:
                    raise ValueError("overlapping or misplaced word")
                position = word.end_ms
            for timed in [s, *(s.words or [])]:
                if timed.src_out != min(self.frame_count, (timed.end_ms * 30 + 999) // 1000):
                    raise ValueError("invalid converted end")
        return self


class Evidence(Interval):
    id: ID
    asset_id: ID
    analyzer: ID
    version: str = VERSION
    observation: str
    origin: Origin
    configuration: dict[str, str | int | float]
    values: dict[str, str | Number | list[int] | list[float]]
    warning: str | None = None


class Visual(Wire):
    motion_mad: Number
    sharpness_laplacian_variance: Number
    brightness_mean: Number
    brightness_p10: Number
    brightness_p90: Number


class Rhythm(Wire):
    duration_seconds: Number
    rms: Number
    peak_onset_strength: Number
    onset_frames: list[Frame]
    beat_seconds: list[Number]
    beat_frames: list[Frame]
    tempo_bpm: Number | None
    timing_origin: Literal["detected", "unknown"]
    warnings: list[str]


class MusicAnalysis(Rhythm):
    asset_id: ID
    master_sha256: Digest
    evidence_ids: list[ID]


class Semantic(Interval):
    asset_id: ID
    capability: Literal[
        "reference_style", "description", "relevance", "opening_hook", "narrative_role", "b_roll", "repeated_take"
    ]
    text: Text
    origin: Literal["mocked", "model_inferred"]
    provider: ID
    evidence_id: ID


class CandidateShot(Interval):
    schema_version: Literal[1] = 1
    id: ID
    asset_id: ID
    registry_version: Positive
    duration_frames: Positive
    visual: Visual
    has_audio: bool
    speech_segments: list[int]
    semantic: list[Semantic]
    evidence_ids: list[ID]
    origin: Literal["measured"] = "measured"
    quality: Literal["downsampled_conform"] = "downsampled_conform"

    @model_validator(mode="after")
    def duration(self) -> Self:
        if self.duration_frames != self.src_out - self.src_in:
            raise ValueError("candidate duration mismatch")
        return self


class MediaIntelligenceRecord(Wire):
    duration_seconds: Number
    schema_version: Literal[1] = 1
    metadata: MediaRef
    master_sha256: Digest
    original_sha256: Digest
    derivative_identity: Digest
    pipeline: str = VERSION
    orientation: Literal["portrait", "landscape", "square"]
    boundaries: list[Frame]
    visual: Visual
    candidates: list[CandidateShot]
    audio_activity: list[Interval]
    transcript: CanonicalTranscript | None
    exact_duplicate_sources: list[ID]
    evidence_ids: list[ID]
    unavailable: list[str]
    warnings: list[str]

    @model_validator(mode="after")
    def bounds(self) -> Self:
        a = self.metadata
        if a.kind != "video" or not self.candidates or self.boundaries != [c.src_in for c in self.candidates]:
            raise ValueError("invalid source partition")
        if self.duration_seconds != a.frame_count / 30:
            raise ValueError("source duration mismatch")
        cursor = 0
        for c in self.candidates:
            if (c.asset_id, c.registry_version, c.src_in, c.has_audio) != (
                a.id,
                a.registry_version,
                cursor,
                a.has_audio,
            ):
                raise ValueError("candidate does not belong to this partition")
            if any(s.asset_id != a.id or s.src_in < c.src_in or s.src_out > c.src_out for s in c.semantic):
                raise ValueError("semantic outside candidate")
            if any(
                i < 0
                or not self.transcript
                or i >= len(self.transcript.segments)
                or self.transcript.segments[i].src_out <= c.src_in
                or self.transcript.segments[i].src_in >= c.src_out
                for i in c.speech_segments
            ):
                raise ValueError("invalid speech association")
            cursor = c.src_out
        if cursor != a.frame_count or any(i.src_out > cursor for i in self.audio_activity):
            raise ValueError("source bounds exceeded")
        if self.transcript and (
            not a.has_audio or self.transcript.asset_id != a.id or self.transcript.frame_count != cursor
        ):
            raise ValueError("transcript source mismatch")
        return self


class Pacing(Wire):
    durations: list[Positive]
    shot_count: Positive
    mean_frames: Number
    median_frames: Number
    std_frames: Number
    cuts_per_10s: Number


class ReferenceObservation(Wire):
    metadata: MediaRef
    master_sha256: Digest
    duration_seconds: Number
    boundaries: list[Frame]
    pacing: Pacing
    visual: Visual
    rhythm: Rhythm | None
    cuts_near_beats: int | None
    evidence_ids: list[ID]

    @model_validator(mode="after")
    def partition(self) -> Self:
        ends = self.boundaries[1:] + [self.metadata.frame_count]
        if (
            self.metadata.kind != "video"
            or self.boundaries[:1] != [0]
            or self.duration_seconds != self.metadata.frame_count / 30
            or [end - start for start, end in zip(self.boundaries, ends, strict=True)] != self.pacing.durations
            or len(ends) != self.pacing.shot_count
        ):
            raise ValueError("reference shot partition mismatch")
        return self


class EditingStyleProfile(Wire):
    schema_version: Literal[1] = 1
    profile_id: Digest
    workspace_id: ID
    project_id: ID
    pipeline: str = VERSION
    aggregation_policy: str = POLICY
    created_at: Stamp
    reference_ids: list[ID]
    reference_digests: list[Digest]
    references: list[ReferenceObservation]
    pacing: Pacing
    visual: Visual
    median_spread_frames: Number
    disagreements: list[str]
    evidence_ids: list[ID]
    quality: str
    unknown: list[str]


class AnalysisBundle(Wire):
    schema_version: Literal[1] = 1
    bundle_id: Digest
    workspace_id: ID
    project_id: ID
    inputs: Selection
    profile: EditingStyleProfile
    sources: list[MediaIntelligenceRecord]
    music: MusicAnalysis | None
    evidence: list[Evidence]
    warnings: list[str]
    limits: dict[str, int]

    @model_validator(mode="after")
    def links(self) -> Self:
        profile = self.profile
        if (profile.workspace_id, profile.project_id) != (self.workspace_id, self.project_id):
            raise ValueError("profile scope mismatch")
        if (
            profile.reference_ids != self.inputs.references
            or [r.metadata.id for r in profile.references] != self.inputs.references
        ):
            raise ValueError("reference role mismatch")
        if [s.metadata.id for s in self.sources] != self.inputs.sources or (
            self.music.asset_id if self.music else None
        ) != self.inputs.music:
            raise ValueError("source or music role mismatch")
        by_id = {e.id: e for e in self.evidence}
        if len(by_id) != len(self.evidence):
            raise ValueError("duplicate evidence")
        for item in [*profile.references, *self.sources]:
            for eid in item.evidence_ids:
                e = by_id.get(eid)
                if not e or e.asset_id != item.metadata.id or e.src_out > item.metadata.frame_count:
                    raise ValueError("invalid evidence link")
        candidate_ids = set()
        for source in self.sources:
            for c in source.candidates:
                if c.id in candidate_ids or not set(c.evidence_ids).issubset(source.evidence_ids):
                    raise ValueError("invalid candidate identity or evidence")
                if any(
                    s.evidence_id not in c.evidence_ids or by_id[s.evidence_id].origin != s.origin for s in c.semantic
                ):
                    raise ValueError("unlinked semantic observation")
                candidate_ids.add(c.id)
        if not set(profile.evidence_ids).issubset(by_id) or (
            self.music
            and any(i not in by_id or by_id[i].asset_id != self.music.asset_id for i in self.music.evidence_ids)
        ):
            raise ValueError("missing profile or music evidence")
        return self

    def candidate(self, asset_id, candidate_id):
        for source in self.sources:
            if source.metadata.id == asset_id:
                for shot in source.candidates:
                    if shot.id == candidate_id:
                        return shot
        raise ValueError("ineligible source or unknown candidate")
