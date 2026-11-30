"""Local fixture adapters and typed extension points. No network transport."""

import time
from dataclasses import dataclass
from threading import Event
from typing import Literal, Protocol

from pydantic import Field, ValidationError

from .contracts import (
    ID,
    CanonicalTranscript,
    Confidence,
    Frame,
    Interval,
    Semantic,
    SpeechSegment,
    Text,
    TimedText,
    Wire,
)


class ProviderError(Exception):
    def __init__(
        self,
        code: Literal["timeout", "cancelled", "budget_exhausted", "unsupported", "invalid_response", "unavailable"],
    ):
        self.code = code
        super().__init__(code)


@dataclass
class Budget:
    deadline: float
    remaining: int
    cancelled: Event

    def check(self):
        if self.cancelled.is_set():
            raise ProviderError("cancelled")
        if time.monotonic() >= self.deadline:
            raise ProviderError("timeout")

    def reserve(self):
        self.check()
        if self.remaining < 1:
            raise ProviderError("budget_exhausted")
        self.remaining -= 1


class SemanticRequest(Interval):
    asset_id: ID
    capability: str
    evidence_id: ID


class SemanticProvider(Protocol):
    identifier: str
    origin: Literal["mocked", "model_inferred"]

    def describe(self, request: SemanticRequest, budget: Budget) -> Semantic: ...


class FixtureProvider:
    identifier = "fixture"
    origin = "mocked"

    def describe(self, request, budget):
        if request.capability != "description":
            raise ProviderError("unsupported")
        return Semantic(
            **request.model_dump(), provider="fixture", origin="mocked", text="Synthetic description fixture"
        )


def interpret(provider: SemanticProvider, request: SemanticRequest, budget: Budget):
    budget.reserve()
    try:
        raw = provider.describe(request, budget)
        note = Semantic.model_validate(raw.model_dump() if isinstance(raw, Semantic) else raw)
        budget.check()
        if note.provider != provider.identifier or note.origin != provider.origin:
            raise ProviderError("invalid_response")
        if any(getattr(note, k) != getattr(request, k) for k in request.model_fields_set):
            raise ProviderError("invalid_response")
        return note
    except ProviderError:
        raise
    except TimeoutError as exc:
        raise ProviderError("timeout") from exc
    except ValidationError as exc:
        raise ProviderError("invalid_response") from exc
    except Exception as exc:
        raise ProviderError("unavailable") from exc


class Word(Wire):
    text: Text
    start_ms: Frame
    end_ms: Frame
    confidence: Confidence | None = None


class Utterance(Word):
    language: str | None = None
    speaker: str | None = None
    words: list[Word] | None = None


class SpeechResponse(Wire):
    provider: ID
    model: str | None = None
    origin: Literal["mocked", "model_inferred"]
    timing_uncertainty_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    segments: list[Utterance]


class SpeechProvider(Protocol):
    def transcribe(self, asset_id: str, budget: Budget) -> SpeechResponse: ...


def transcript(ref, response: SpeechResponse):
    if response.segments and not ref.has_audio:
        raise ValueError("text on silent source")

    def timed(w):
        return TimedText(
            **w.model_dump(include={"text", "start_ms", "end_ms", "confidence"}),
            src_in=w.start_ms * 30 // 1000,
            src_out=min(ref.frame_count, (w.end_ms * 30 + 999) // 1000),
        )

    segments = [
        SpeechSegment(
            **timed(s).model_dump(),
            language=s.language,
            speaker=s.speaker,
            words=None if s.words is None else [timed(w) for w in s.words],
        )
        for s in response.segments
    ]
    missing = []
    if any(s.words is None for s in segments) or not segments:
        missing.append("word_timing")
    if any(s.speaker is None for s in segments) or not segments:
        missing.append("speaker_labels")
    return CanonicalTranscript(
        asset_id=ref.id,
        frame_count=ref.frame_count,
        provider=response.provider,
        model=response.model,
        origin=response.origin,
        languages=sorted({s.language for s in segments if s.language}),
        segments=segments,
        timing_uncertainty_ms=response.timing_uncertainty_ms,
        unavailable=missing,
    )


class FixtureSpeech:
    """Prewritten payload used only on explicit fixture requests."""

    def __init__(self, activity):
        self.activity = activity

    def transcribe(self, asset_id, budget):
        budget.reserve()
        segments = []
        if self.activity:
            span = self.activity[0]
            segments.append(
                Utterance(
                    text="வணக்கம் Clipsona",
                    language="ta-en",
                    start_ms=(span.src_in * 1000 + 29) // 30,
                    end_ms=span.src_out * 1000 // 30,
                )
            )
        return SpeechResponse(provider="fixture", origin="mocked", segments=segments)
