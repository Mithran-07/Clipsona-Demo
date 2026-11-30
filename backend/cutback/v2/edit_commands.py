"""Pure command evaluation over a validated timeline and trusted project asset catalog."""

import unicodedata

from pydantic import ValidationError

from . import edit_contract as c
from .projects import Problem
from .timeline import Audio, Caption, MediaRef, Music, Segment, TimelineV1, manual_provenance


def duration(doc):
    return doc.sequence[-1].end if doc.sequence else 0


def require(condition, code):
    if not condition:
        raise Problem(422, code)


def target(items, identifier):
    for item in items:
        if item.id == identifier:
            return item
    raise Problem(422, "TARGET_NOT_FOUND", id=identifier)


def selected(doc, cmd, selection):
    if selection is None:
        return
    kind = selection.kind
    allowed = False
    if kind == "music":
        allowed = isinstance(cmd, (c.SetMusic, c.SetMusicGain, c.SetMusicMute, c.RemoveMusic))
    elif kind == "clip":
        allowed = isinstance(cmd, (c.TrimClip, c.DeleteClip, c.SplitClip, c.ReplaceClip, c.SetClipGain, c.SetClipMute))
        allowed = allowed and cmd.id == selection.id
    elif kind == "caption":
        allowed = isinstance(cmd, (c.UpdateCaption, c.RemoveCaption)) and cmd.id == selection.id
    elif kind == "range":
        require(0 <= selection.start < selection.end <= duration(doc), "INVALID_SELECTION")
        if isinstance(cmd, (c.UpdateCaption, c.RemoveCaption, c.SetClipGain, c.SetClipMute)):
            cue = isinstance(cmd, (c.UpdateCaption, c.RemoveCaption))
            item = target(doc.captions if cue else doc.sequence, cmd.id)
            allowed = selection.start <= item.start and item.end <= selection.end
            if isinstance(cmd, c.UpdateCaption):
                allowed = allowed and selection.start <= cmd.start < cmd.end <= selection.end
    require(allowed, "OUTSIDE_SELECTION")


def apply(doc, cmd, assets):
    def register(asset_id, kind):
        a = assets.get(asset_id)
        if a is None:
            raise Problem(404, "ASSET_NOT_FOUND")
        require(a.kind == kind, "ASSET_KIND_MISMATCH")
        if all(item.id != a.id for item in doc.assets):
            doc.assets.append(a)
        return a

    if isinstance(cmd, c.AddClip):
        require(cmd.at <= len(doc.sequence), "INVALID_INSERT_POSITION")
        register(cmd.asset_id, "video")
        doc.sequence.insert(
            cmd.at,
            Segment(
                id=cmd.id,
                asset_id=cmd.asset_id,
                src_in=cmd.src_in,
                src_out=cmd.src_out,
                start=0,
                end=0,
                audio=Audio(mute=False, gain_milli=1000),
                provenance=manual_provenance(cmd.id),
            ),
        )
    elif isinstance(cmd, (c.CueFields, c.RemoveCaption)):
        existing = next((cue for cue in doc.captions if cue.id == cmd.id), None)
        if isinstance(cmd, c.AddCaption):
            require(existing is None, "DUPLICATE_ID")
        else:
            require(existing is not None, "TARGET_NOT_FOUND")
        if isinstance(cmd, c.RemoveCaption):
            doc.captions.remove(existing)
        else:
            text = unicodedata.normalize("NFC", cmd.text)
            cue = Caption(
                **cmd.model_dump(exclude={"type", "text"}), text=text, origin=existing.origin if existing else "manual"
            )
            if existing:
                doc.captions[doc.captions.index(existing)] = cue
            else:
                doc.captions.append(cue)
    elif isinstance(cmd, c.SetMusic):
        register(cmd.asset_id, "music")
        doc.music = Music(**cmd.model_dump(exclude={"type"}))
    elif isinstance(cmd, c.RemoveMusic):
        doc.music = None
    elif isinstance(cmd, (c.SetMusicGain, c.SetMusicMute)):
        require(doc.music is not None, "MUSIC_REQUIRED")
        if isinstance(cmd, c.SetMusicGain):
            doc.music.gain_milli = cmd.gain_milli
        else:
            doc.music.mute = cmd.mute
    else:
        s = target(doc.sequence, cmd.id)
        if isinstance(cmd, c.TrimClip):
            s.src_in, s.src_out = cmd.src_in, cmd.src_out
        elif isinstance(cmd, c.SplitClip):
            require(s.start < cmd.frame < s.end, "INVALID_SPLIT_FRAME")
            cut = s.src_in + cmd.frame - s.start
            right = s.model_copy(
                deep=True, update={"id": cmd.new_id, "src_in": cut, "provenance": manual_provenance(cmd.new_id)}
            )
            s.src_out = cut
            doc.sequence.insert(doc.sequence.index(s) + 1, right)
        elif isinstance(cmd, c.ReorderClip):
            require(cmd.to < len(doc.sequence), "INVALID_SEQUENCE_POSITION")
            doc.sequence.remove(s)
            doc.sequence.insert(cmd.to, s)
        elif isinstance(cmd, c.DeleteClip):
            doc.sequence.remove(s)
        elif isinstance(cmd, c.ReplaceClip):
            register(cmd.asset_id, "video")
            s.asset_id, s.src_in, s.src_out = cmd.asset_id, cmd.src_in, cmd.src_in + s.end - s.start
        elif isinstance(cmd, (c.SetClipGain, c.SetClipMute)):
            require(assets[s.asset_id].has_audio, "NO_SOURCE_AUDIO")
            if isinstance(cmd, c.SetClipGain):
                s.audio.gain_milli = cmd.gain_milli
            else:
                s.audio.mute = cmd.mute
        else:
            raise Problem(422, "UNSUPPORTED_COMMAND")


def evaluate(
    base: TimelineV1, packet: c.EditTransaction, assets: dict[str, MediaRef], *, allow_trim_caption_ripple=False
) -> TimelineV1:
    require(packet.base_revision == base.revision, "BASE_REVISION_MISMATCH")
    for a in base.assets:
        if a != assets.get(a.id):
            raise Problem(422, "ASSET_METADATA_MISMATCH", asset_id=a.id)
    doc = base.model_copy(deep=True)
    for index, cmd in enumerate(packet.commands):
        try:
            selected(doc, cmd, packet.selection)
            end_before = duration(doc)
            apply(doc, cmd, assets)
            cursor = 0
            for s in doc.sequence:
                s.start = cursor
                cursor += s.src_out - s.src_in
                s.end = cursor
            if cursor < end_before:
                for cue in doc.captions:
                    if cue.end > cursor:
                        require(
                            packet.selection is None or (allow_trim_caption_ripple and isinstance(cmd, c.TrimClip)),
                            "CAPTION_OUTSIDE_SELECTION",
                        )
                        cue.end = cursor
                doc.captions = [cue for cue in doc.captions if cue.start < cue.end]
            # The frozen schema permits whitespace-only text. Studio validates every surviving cue with JS trim.
            for cue in doc.captions:
                require(
                    any(
                        unicodedata.category(ch) != "Zs" and ch not in "\t\n\v\f\r\u2028\u2029\ufeff" for ch in cue.text
                    ),
                    "EMPTY_CAPTION",
                )
            doc = TimelineV1.model_validate(doc.model_dump())
        except Problem as error:
            raise Problem(error.status, error.code, **error.fields, command_index=index) from error
        except ValidationError as error:
            raise Problem(
                422, "INVALID_COMMAND_RESULT", command_index=index, detail=error.errors()[0]["msg"]
            ) from error
    return doc
