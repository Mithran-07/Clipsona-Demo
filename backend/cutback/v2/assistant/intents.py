"""Closed English grammar for one selected target on a saved timeline."""

import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal, Protocol

from pydantic import Field, ValidationError

from .. import edit_contract as cmd
from ..edit_commands import target
from ..projects import Problem
from ..timeline import ID, Gain, Positive, Wire


class Target(Wire):
    kind: Literal["clip", "caption", "music"]
    id: ID


class RequestBody(Wire):
    base_revision: Positive
    instruction: Annotated[str, Field(min_length=1, max_length=512)]
    target: Target | None = None


class Mute(Wire):
    type: Literal["mute"]
    mute: bool


class Volume(Wire):
    type: Literal["volume"]
    gain_milli: Gain


class Trim(Wire):
    type: Literal["trim"]
    edge: Literal["beginning", "end"]
    frames: Annotated[int, Field(ge=1, le=899)]


class CaptionText(Wire):
    type: Literal["caption_text"]
    text: Annotated[str, Field(min_length=1, max_length=160)]


Operation = Annotated[Mute | Volume | Trim | CaptionText, Field(discriminator="type")]


class Interpretation(Wire):
    target: Target
    operation: Operation


class IntentProvider(Protocol):
    def interpret(self, request: RequestBody) -> Interpretation: ...


def clarification(code, message):
    return Problem(422, code, detail=message)


CLIP = r"(?:(?:this|the selected|selected|the) )?clip"
MUSIC = r"(?:(?:the|this|selected|the selected) )?(?:background )?music(?: lane)?"
CAPTION = r"(?:(?:this|the selected|selected|the) )?caption"
WORDS = dict(one=1, two=2, three=3, four=4, five=5, six=6, ten=10, half="0.5")
AMOUNT = r"(?P<amount>-?\d{1,6}(?:\.\d{1,6})?|one|two|three|four|five|six|ten|half) (?P<unit>seconds?|frames?)"


def trim_amount(match, edge):
    value = match["amount"].lower()
    number = Decimal(WORDS.get(value, value))
    if match["unit"].lower().startswith("second"):
        number = (number * 30).to_integral_value(rounding=ROUND_HALF_UP)
    if number != int(number) or not 1 <= number <= 899:
        raise clarification("INVALID_TRIM", "Use a positive trim of at least one whole frame and leave one frame.")
    return Trim(type="trim", edge=edge, frames=int(number))


def grammar(instruction):
    text = instruction.strip().removesuffix(".").strip()
    text = re.sub(r"^please\s+", "", text, flags=re.I)

    def match(pattern):
        return re.fullmatch(pattern, text, re.I)

    for kind, noun in (("clip", CLIP), ("music", MUSIC)):
        if m := match(rf"(mute|unmute) {noun}"):
            return kind, Mute(type="mute", mute=m[1].lower() == "mute")
        if m := match(
            rf"(?:set|change) (?:{noun}(?:'s)? (?:volume|gain)|(?:the )?volume of {noun}) to (-?\d{{1,6}}(?:\.\d{{1,6}})?)\s*(?:%|percent)"
        ):
            gain = Decimal(m[1]) * 10
            if not 0 <= gain <= 1000 or gain != int(gain):
                raise clarification("INVALID_GAIN", "Choose 0–100% in increments of 0.1%.")
            return kind, Volume(type="volume", gain_milli=int(gain))
    if m := match(rf"(?:shorten|trim) {CLIP} by {AMOUNT}"):
        return "clip", trim_amount(m, "end")
    if m := match(rf"(?:remove|trim|cut) {AMOUNT} (?:from|off) (?:the )?(beginning|start|end) of {CLIP}"):
        return "clip", trim_amount(m, "end" if m[3].lower() == "end" else "beginning")
    if m := match(rf'(?:change|update|set) {CAPTION}(?: text)? to (?:"([^"\n]+)"|“([^”\n]+)”)'):
        caption = unicodedata.normalize("NFC", m[1] or m[2])
        if not caption.strip() or len(caption) > 160:
            raise clarification("INVALID_CAPTION", "Supply 1–160 characters of caption text.")
        return "caption", CaptionText(type="caption_text", text=caption)
    raise clarification(
        "CLARIFY_INSTRUCTION",
        "Choose one change, such as “Mute this clip” or “Remove five frames from the end of this clip”.",
    )


class DeterministicProvider:
    def interpret(self, request):
        kind, operation = grammar(request.instruction)
        if not request.target or request.target.kind != kind:
            raise clarification("SELECT_TARGET", f"Select a {kind} before requesting this change.")
        return Interpretation(target=request.target, operation=operation)


class FixtureProvider:
    def __init__(self, response):
        self.response = response

    def interpret(self, request):
        return self.response


def interpret(request, provider=None):
    parsed = DeterministicProvider().interpret(request)
    if provider is None:
        return parsed, "deterministic"
    try:
        response = provider.interpret(request.model_copy(deep=True))
        if isinstance(response, Interpretation):
            response = response.model_dump()
        candidate = Interpretation.model_validate(response)
    except (ValidationError, TimeoutError, ValueError):
        raise Problem(422, "INVALID_PROVIDER_INTENT") from None
    if candidate != parsed:
        raise Problem(422, "PROVIDER_INTENT_MISMATCH")
    return candidate, "mocked"


def resolve(doc, selected):
    if selected.kind == "music":
        if doc.music is None or doc.music.asset_id != selected.id:
            raise Problem(422, "TARGET_NOT_FOUND")
        return doc.music
    return target(doc.sequence if selected.kind == "clip" else doc.captions, selected.id)


def compile_command(doc, intent):
    selected, op = intent.target, intent.operation
    item = resolve(doc, selected)
    if isinstance(op, Trim) and selected.kind == "clip":
        if op.frames >= item.src_out - item.src_in:
            raise clarification("INVALID_TRIM", "Leave at least one frame of the selected clip.")
        return cmd.TrimClip(
            type="TrimClip",
            id=item.id,
            src_in=item.src_in + (op.frames if op.edge == "beginning" else 0),
            src_out=item.src_out - (op.frames if op.edge == "end" else 0),
        )
    if isinstance(op, CaptionText) and selected.kind == "caption":
        return cmd.UpdateCaption(type="UpdateCaption", **item.model_dump(exclude={"origin", "text"}), text=op.text)
    if isinstance(op, Mute):
        if selected.kind == "clip":
            return cmd.SetClipMute(type="SetClipMute", id=item.id, mute=op.mute)
        if selected.kind == "music":
            return cmd.SetMusicMute(type="SetMusicMute", mute=op.mute)
    if isinstance(op, Volume):
        if selected.kind == "clip":
            return cmd.SetClipGain(type="SetClipGain", id=item.id, gain_milli=op.gain_milli)
        if selected.kind == "music":
            return cmd.SetMusicGain(type="SetMusicGain", gain_milli=op.gain_milli)
    raise Problem(422, "OUTSIDE_SELECTION")


def verify_scope(base, actual, intent):
    """Independent expected creative fields and derived ripple, before server provenance is attached."""
    expected = base.model_copy(deep=True)
    item = resolve(expected, intent.target)
    op = intent.operation
    if isinstance(op, Trim):
        if op.edge == "end":
            item.src_out -= op.frames
        else:
            item.src_in += op.frames
        cursor = 0
        for segment in expected.sequence:
            segment.start = cursor
            cursor += segment.src_out - segment.src_in
            segment.end = cursor
        expected.captions = [c for c in expected.captions if c.start < cursor]
        for cue in expected.captions:
            cue.end = min(cue.end, cursor)
    elif isinstance(op, CaptionText):
        item.text = op.text
    else:
        audio = item.audio if intent.target.kind == "clip" else item
        if isinstance(op, Volume):
            audio.gain_milli = op.gain_milli
        else:
            audio.mute = op.mute
    if actual != expected:
        raise Problem(422, "ASSISTANT_SCOPE_VIOLATION")
    if actual == base:
        raise clarification("NO_CHANGE", "The selected target already has that value.")
