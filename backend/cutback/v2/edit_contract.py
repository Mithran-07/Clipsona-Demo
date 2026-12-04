"""Version 1 of the closed editing transaction wire contract."""

from typing import Annotated, Literal

from pydantic import Field

from .timeline import ID, Audio, Frame, Gain, Positive, Wire


class Target(Wire):
    id: ID


class AddClip(Target):
    type: Literal["AddClip"]
    asset_id: ID
    at: Frame
    src_in: Frame
    src_out: Frame


class DeleteClip(Target):
    type: Literal["DeleteClip"]


class TrimClip(Target):
    type: Literal["TrimClip"]
    src_in: Frame
    src_out: Frame


class SplitClip(Target):
    type: Literal["SplitClip"]
    frame: Frame
    new_id: ID


class ReorderClip(Target):
    type: Literal["ReorderClip"]
    to: Frame


class ReplaceClip(Target):
    type: Literal["ReplaceClip"]
    asset_id: ID
    src_in: Frame


class SetClipGain(Target):
    type: Literal["SetClipGain"]
    gain_milli: Gain


class SetClipMute(Target):
    type: Literal["SetClipMute"]
    mute: bool


class CueFields(Target):
    text: Annotated[str, Field(max_length=640)]
    start: Frame
    end: Frame
    x: Gain
    y: Gain
    font_id: Literal["demo-bold"]
    size_px: Annotated[int, Field(ge=12, le=100)]


class AddCaption(CueFields):
    type: Literal["AddCaption"]


class UpdateCaption(CueFields):
    type: Literal["UpdateCaption"]


class RemoveCaption(Target):
    type: Literal["RemoveCaption"]


class SetMusic(Audio):
    type: Literal["SetMusic"]
    asset_id: ID
    src_in: Frame


class SetMusicGain(Wire):
    type: Literal["SetMusicGain"]
    gain_milli: Gain


class SetMusicMute(Wire):
    type: Literal["SetMusicMute"]
    mute: bool


class RemoveMusic(Wire):
    type: Literal["RemoveMusic"]


Command = Annotated[
    AddClip
    | DeleteClip
    | TrimClip
    | SplitClip
    | ReorderClip
    | ReplaceClip
    | SetClipGain
    | SetClipMute
    | AddCaption
    | UpdateCaption
    | RemoveCaption
    | SetMusic
    | SetMusicGain
    | SetMusicMute
    | RemoveMusic,
    Field(discriminator="type"),
]


class ItemSelection(Target):
    kind: Literal["clip", "caption"]


class MusicSelection(Wire):
    kind: Literal["music"]


class RangeSelection(Wire):
    kind: Literal["range"]
    start: Frame
    end: Frame


class EditTransaction(Wire):
    contract_version: Annotated[int, Field(ge=1, le=1)]
    base_revision: Positive
    operation_id: ID
    commands: Annotated[list[Command], Field(min_length=1, max_length=64)]
    selection: Annotated[ItemSelection | MusicSelection | RangeSelection, Field(discriminator="kind")] | None = None
    proposal_ref: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None
