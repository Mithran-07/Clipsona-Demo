"""Ground truth comes from authored frames, sample positions and literal speech payloads."""

import time
from threading import Event

import numpy as np
import pytest
from pydantic import ValidationError
from scipy.ndimage import gaussian_filter

from analysis_schema import export
from cutback.v2.analysis import contracts as c
from cutback.v2.analysis import measure
from cutback.v2.analysis.providers import (
    Budget,
    FixtureProvider,
    ProviderError,
    SemanticRequest,
    SpeechResponse,
    interpret,
    transcript,
)
from cutback.v2.timeline import MediaRef


def test_serialized_contract():
    for path, content in export().items():
        assert path.read_text() == content


def test_authored_card_boundaries_motion_blur_and_exposure():
    rgb = np.zeros((60, 48, 64, 3), np.uint8)
    rgb[6:30] = 220
    starts, visual = measure.measures(rgb, 40)
    assert starts == [0, 6, 30]
    assert visual(0, 6).motion_mad == 0 and visual(6, 30).brightness_mean == pytest.approx(220, abs=0.01)
    assert visual(0, 60).brightness_p10 == 0 and visual(0, 60).brightness_p90 > 219
    bars = np.tile(np.array([0, 0, 255, 255], np.uint8), 16)
    moving = np.stack([np.broadcast_to(np.roll(bars, i)[None, :, None], (48, 64, 3)) for i in range(6)])
    _, sharp = measure.measures(moving, 40)
    _, blur = measure.measures(gaussian_filter(moving, sigma=(0, 0, 2, 0)), 40)
    assert sharp(0, 6).motion_mad > 100
    assert sharp(0, 6).sharpness_laplacian_variance > 100 * blur(0, 6).sharpness_laplacian_variance
    assert measure.measures(rgb[:1], 40)[0] == [0]


def test_activity_and_irregular_timing():
    x = np.zeros((48000, 2), np.float32)
    x[12000:24000] = [0.2, -0.2]
    assert [v.model_dump() for v in measure.activity(x, 120)] == [{"src_in": 30, "src_out": 60}]
    for t in [0.25, 0.79, 1.6, 2.75]:
        x[int(t * 12000) : int(t * 12000) + 240] = 0.8
    r = measure.rhythm(x, 4)
    assert r.tempo_bpm is None and r.beat_frames == [] and r.onset_frames
    assert measure.rhythm(np.zeros((200, 2)), 1 / 60).timing_origin == "unknown"


def test_detected_positions_arent_straightened():
    x = np.zeros((48000, 2))
    # Within the regularity tolerance, with intentional timing variation.
    frames = [6, 21, 37, 51, 67, 83, 98, 114]
    for f in frames:
        x[f * 400 : f * 400 + 240] = 0.3
    r = measure.rhythm(x, 4)
    assert r.beat_frames == frames
    assert r.tempo_bpm == pytest.approx(116, abs=5)


REF = MediaRef(
    id="video", kind="video", label="fixture", width=64, height=48, registry_version=1, frame_count=30, has_audio=True
)


def speech(rows, ref=REF):
    return transcript(ref, SpeechResponse(provider="fixture", origin="mocked", segments=rows))


@pytest.mark.parametrize("language,text", [("en", "Hello"), ("ta", "வணக்கம்"), ("ta-en", "இது Clipsona")])
def test_transcript_preserves_provider_clock(language, text):
    t = speech([dict(text=text, language=language, start_ms=34, end_ms=1550, speaker="speaker-1")])
    s = t.segments[0]
    assert (s.src_in, s.src_out, s.start_ms, s.end_ms) == (1, 30, 34, 1550)
    assert s.words is None and "word_timing" in t.unavailable and t.origin == "mocked"
    assert t.languages == [language] and s.text == text


@pytest.mark.parametrize(
    "rows",
    [
        [dict(text="no", start_ms=500, end_ms=300)],
        [dict(text="late", start_ms=1100, end_ms=1500)],
        [dict(text="one", start_ms=0, end_ms=550), dict(text="two", start_ms=500, end_ms=660)],
        [dict(text="wrap", start_ms=100, end_ms=500, words=[dict(text="outside", start_ms=50, end_ms=150)])],
        [dict(text="bad", start_ms="0", end_ms=200)],
    ],
)
def test_bad_transcript(rows):
    with pytest.raises(ValueError):
        speech(rows)


def test_speech_words_and_silence():
    quiet = REF.model_copy(update={"has_audio": False})
    assert speech([], quiet).segments == []
    with pytest.raises(ValueError, match="silent"):
        speech([dict(text="hello", start_ms=0, end_ms=100)], quiet)
    t = speech(
        [
            dict(
                text="hello",
                start_ms=1,
                end_ms=901,
                words=[dict(text="hello", start_ms=30, end_ms=800, confidence=0.7)],
            )
        ]
    )
    assert t.segments[0].words[0].src_out == 24 and t.segments[0].words[0].confidence == 0.7


@pytest.mark.parametrize("mode", ["unsupported", "budget_exhausted", "cancelled", "timeout", "invalid_response"])
def test_provider_guards(mode):
    req = SemanticRequest(asset_id="video", src_in=0, src_out=1, capability="description", evidence_id="e")
    budget = Budget(time.monotonic() + 10, 1, Event())
    provider = FixtureProvider()
    if mode == "unsupported":
        req.capability = "b_roll"
    if mode == "budget_exhausted":
        budget.remaining = 0
    if mode == "cancelled":
        budget.cancelled.set()
    if mode == "timeout":
        budget.deadline = 0
    if mode == "invalid_response":

        class Wrong(FixtureProvider):
            def describe(self, request, budget):
                return {**super().describe(request, budget).model_dump(), "src_out": 2}

        provider = Wrong()
    with pytest.raises(ProviderError, match=mode):
        interpret(provider, req, budget)


@pytest.mark.parametrize(
    "change",
    [
        {"sources": ["r"]},
        {"references": []},
        {"references": ["a", "b", "c", "d"]},
        {"rights_confirmed": False},
        {"music": "s"},
        {"scene_threshold": 0},
    ],
)
def test_selection_contract(change):
    with pytest.raises(ValidationError):
        c.Selection.model_validate({**dict(references=["r"], sources=["s"], rights_confirmed=True), **change})


def test_published_example_resolves_every_planner_candidate():
    from analysis_schema import ROOT

    bundle = c.AnalysisBundle.model_validate_json((ROOT / "contracts/analysis-v1/example.json").read_text())
    for source in bundle.sources:
        for candidate in source.candidates:
            assert bundle.candidate(source.metadata.id, candidate.id) == candidate
            assert all(eid in source.evidence_ids for eid in candidate.evidence_ids)
    assert any(s.transcript and s.transcript.origin == "mocked" for s in bundle.sources)
