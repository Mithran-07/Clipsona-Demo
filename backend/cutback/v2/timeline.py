"""Timeline v1 wire contract. Coordinates are half-open 30 fps conform frames."""

import unicodedata
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ID = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,96}$")]
Frame = Annotated[int, Field(ge=0, le=2**31 - 1)]
Positive = Annotated[int, Field(ge=1, le=2**31 - 1)]
Gain = Annotated[int, Field(ge=0, le=1000)]
Origin = Literal["manual", "gemini", "mock", "heuristic", "deterministic"]
Stamp = Annotated[str, Field(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?Z$")]


class Wire(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Rate(Wire):
    num: Annotated[int, Field(ge=30, le=30)]
    den: Annotated[int, Field(ge=1, le=1)]


class Canvas(Wire):
    width: Annotated[int, Field(ge=720, le=720)]
    height: Annotated[int, Field(ge=1280, le=1280)]


class Render(Wire):
    format: Literal["mp4"]
    video_codec: Literal["h264"]
    audio_codec: Literal["aac"]
    sample_rate: Annotated[int, Field(ge=48000, le=48000)]
    fit: Literal["cover"]


class Audio(Wire):
    mute: bool
    gain_milli: Gain


class Music(Audio):
    asset_id: ID
    src_in: Frame


class MediaRef(Wire):
    id: ID
    kind: Literal["video", "music"]
    label: Annotated[str, Field(min_length=1, max_length=255)]
    registry_version: Positive
    frame_count: Positive
    has_audio: bool
    width: Positive | None
    height: Positive | None

    @model_validator(mode="after")
    def media_shape(self) -> Self:
        if self.kind == "music":
            if self.width is not None or self.height is not None or not self.has_audio:
                raise ValueError("music requires audio and null dimensions")
        elif self.width is None or self.height is None:
            raise ValueError("video requires decoded dimensions")
        return self


class Provenance(Wire):
    origin: Origin
    decision_id: ID
    evidence_ids: Annotated[list[Annotated[str, Field(max_length=160)]], Field(max_length=32)]
    reason: Annotated[str, Field(max_length=500)]
    modified_fields: Annotated[list[ID], Field(max_length=16)]


def manual_provenance(segment_id: str) -> Provenance:
    return Provenance(origin="manual", decision_id=segment_id, evidence_ids=[], reason="", modified_fields=[])


class Segment(Wire):
    id: ID
    asset_id: ID
    src_in: Frame
    src_out: Frame
    start: Frame
    end: Frame
    audio: Audio
    provenance: Provenance


class Caption(Wire):
    id: ID
    text: Annotated[str, Field(min_length=1, max_length=160)]
    start: Frame
    end: Frame
    x: Gain
    y: Gain
    font_id: Literal["demo-bold"]
    size_px: Annotated[int, Field(ge=12, le=100)]
    origin: Origin

    @field_validator("text")
    @classmethod
    def require_nfc(cls, text: str) -> str:
        if not unicodedata.is_normalized("NFC", text):
            raise ValueError("caption text must use NFC")
        return text


class TimelineV1(Wire):
    schema_version: Annotated[int, Field(ge=1, le=1)]
    workspace_id: ID
    project_id: ID
    revision: Positive
    brand_profile_version_id: ID | None
    fps: Rate
    canvas: Canvas
    assets: Annotated[list[MediaRef], Field(max_length=64)]
    sequence: Annotated[list[Segment], Field(max_length=120)]
    captions: Annotated[list[Caption], Field(max_length=60)]
    music: Music | None
    render: Render
    created_at: Stamp
    updated_at: Stamp

    @field_validator("created_at", "updated_at")
    @classmethod
    def valid_instant(cls, value: str) -> str:
        datetime.fromisoformat(value)
        return value

    @model_validator(mode="after")
    def validate_edit(self) -> Self:
        ids = [item.id for group in (self.assets, self.sequence, self.captions) for item in group]
        if len(set(ids)) != len(ids):
            raise ValueError("asset, segment and caption IDs must be distinct")
        assets = {a.id: a for a in self.assets}
        cursor = 0
        for s in self.sequence:
            a = assets.get(s.asset_id)
            if a is None or a.kind != "video" or not 0 <= s.src_in < s.src_out <= a.frame_count:
                raise ValueError(f"invalid source range or asset for segment {s.id}")
            end = cursor + s.src_out - s.src_in
            if (s.start, s.end) != (cursor, end) or end > 900:
                raise ValueError(f"segment {s.id} must span [{cursor},{end}) within 900 frames")
            cursor = end
        previous_end = 0
        for cue in sorted(self.captions, key=lambda item: item.start):
            if not previous_end <= cue.start < cue.end <= cursor:
                raise ValueError(f"invalid or overlapping caption {cue.id}")
            previous_end = cue.end
        if self.music:
            a = assets.get(self.music.asset_id)
            if a is None or a.kind != "music" or self.music.src_in >= a.frame_count:
                raise ValueError("invalid music asset or offset")
        return self

    def require_renderable(self) -> None:
        if not self.sequence:
            raise ValueError("empty sequence is not renderable")


def empty_timeline(workspace: str, project: str, stamp: str) -> TimelineV1:
    return TimelineV1(
        schema_version=1,
        workspace_id=workspace,
        project_id=project,
        revision=1,
        brand_profile_version_id=None,
        fps=Rate(num=30, den=1),
        canvas=Canvas(width=720, height=1280),
        assets=[],
        sequence=[],
        captions=[],
        music=None,
        render=Render(format="mp4", video_codec="h264", audio_codec="aac", sample_rate=48000, fit="cover"),
        created_at=stamp,
        updated_at=stamp,
    )
