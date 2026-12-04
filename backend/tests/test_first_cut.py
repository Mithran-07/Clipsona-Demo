import json
from copy import deepcopy
from pathlib import Path

import pytest
from pydantic import ValidationError

from cutback.v2.analysis.contracts import AnalysisBundle
from cutback.v2.planning.contracts import FixtureIntent, Generate, Preferences, supported_word_spans
from cutback.v2.planning.planner import plan, transaction
from cutback.v2.projects import Problem
from first_cut_evaluation import metrics
from planning_schema import export

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = json.loads((ROOT / "contracts/analysis-v1/example.json").read_text())


def make(b, provider=None, **kw):
    prefs = Preferences.model_validate({"blend": True, **kw})
    return plan(
        b,
        Generate(analysis_id="analysis", bundle_id=b.bundle_id, base_revision=1, preferences=prefs),
        "proposal",
        provider,
    )


@pytest.fixture
def b():
    return AnalysisBundle.model_validate(deepcopy(EXAMPLE))


def test_wire_and_example(b):
    for path, data in export().items():
        assert path.read_text() == data
    a = make(
        b,
        caption="Cafe\u0301",
        include_music=True,
        music_offset=3,
        source_audio="mute",
        source_gain=400,
        creative_brief="fade",
    )
    assert a.actual_frames == a.available_frames == 18 and a.preferences.duration_frames == 360
    assert a.caption.text == "Café" and a.music.src_in == 3 and a.unsupported
    assert any("Fixture transcripts" in w for w in a.warnings) and supported_word_spans(b.sources[0].transcript) == []
    assert a == make(
        b,
        caption="Cafe\u0301",
        include_music=True,
        music_offset=3,
        source_audio="mute",
        source_gain=400,
        creative_brief="fade",
    )
    output = transaction(b, a)
    assert any(c.type == "SetClipMute" for c in output.commands)
    assert any(c.type == "SetClipGain" and c.gain_milli == 400 for c in output.commands)
    assert metrics(b.model_dump(), a.model_dump())["duplicate_frames"] == 0


@pytest.mark.parametrize(
    "kw",
    [
        {"duration_frames": 0},
        {"duration_frames": 901},
        {"duration_frames": True},
        {"caption": " " * 5},
        {"caption": "x" * 161},
        {"source_gain": -1},
        {"source_audio": "loop"},
        {"effect": "crossfade"},
    ],
)
def test_strict_preferences(kw):
    with pytest.raises(ValidationError):
        Preferences(**kw)


@pytest.mark.parametrize(
    "kw",
    [
        {"blend": False},
        {"reference_id": "foreign", "blend": False},
        {"reference_id": "double"},
        {"align_pulses": True},
        {"include_music": True, "music_offset": 9999},
    ],
)
def test_incompatible_preferences(b, kw):
    with pytest.raises(Problem):
        make(b, **kw)


def long_source(b):
    # Pure scheduling fixture. Media-backed 360-frame qualification uses distinct registered masters.
    for s in b.sources:
        s.candidates = s.candidates[:1]
        c = s.candidates[0]
        c.src_in = 0
        c.src_out = c.duration_frames = s.metadata.frame_count = 1200
    return b


def test_distribution_choices_and_caps(b):
    long_source(b)
    fast = make(b, reference_id=b.inputs.references[0], blend=False)
    slow = make(b, reference_id=b.inputs.references[1], blend=False)
    mixed = make(b, blend=True)
    assert fast.actual_frames == slow.actual_frames == mixed.actual_frames == 360
    assert len(fast.decisions) == 60 and len(slow.decisions) == 12
    assert len({d.end - d.start for d in mixed.decisions}) > 1
    assert make(b, duration_frames=900, reference_id=b.inputs.references[1], blend=False).actual_frames == 900
    capped = make(b, duration_frames=900, reference_id=b.inputs.references[0], blend=False, pace="faster", caption="x")
    assert len(transaction(b, capped).commands) <= 64 and any("budget" in w for w in capped.warnings)


def test_pulse_offsets_irregular_and_unknown(b):
    long_source(b)
    b.music.beat_frames = [9, 39, 68, 100]
    a = make(
        b, include_music=True, music_offset=10, align_pulses=True, reference_id=b.inputs.references[1], blend=False
    )
    assert [d.end for d in a.decisions[:3]] == [29, 58, 90]
    assert a.aligned_cuts == 3 and any("bed is silent" in w for w in a.warnings)
    assert metrics(b.model_dump(), a.model_dump())["aligned_cuts"] == 3
    after_pulses = make(b, include_music=True, music_offset=110, align_pulses=True)
    assert metrics(b.model_dump(), after_pulses.model_dump())["aligned_cuts"] is None
    b.music.timing_origin = "unknown"
    b.music.tempo_bpm = None
    unknown = make(b, include_music=True, align_pulses=True)
    assert metrics(b.model_dump(), unknown.model_dump())["aligned_cuts"] is None
    assert make(b).music is None


def test_duplicates_and_minimum(b):
    b.sources[1].original_sha256 = b.sources[0].original_sha256
    unique = make(b)
    assert unique.available_frames == 12 and {d.asset_id for d in unique.decisions} == {b.sources[0].metadata.id}
    b.sources[0].candidates = b.sources[0].candidates[:1]
    b.sources[0].candidates[0].src_out = 1
    assert make(b).actual_frames == 1


@pytest.mark.parametrize(
    "fault",
    [
        "reference",
        "foreign",
        "candidate",
        "range",
        "extra",
        "evidence",
        "effect",
        "timeout",
        "caption",
        "origin",
        "shell",
        "file",
    ],
)
def test_invalid_optional_intent(b, fault):
    class Invalid(FixtureIntent):
        def suggest(self, b, p):
            if fault == "timeout":
                raise TimeoutError()
            raw = super().suggest(b, p).model_dump()
            pick = raw["ordered"][0]
            if fault == "reference":
                pick["asset_id"] = b.inputs.references[0]
            if fault == "foreign":
                pick["asset_id"] = "absent"
            if fault == "candidate":
                pick["candidate_id"] = "absent"
            if fault == "range":
                pick["src_out"] += 100
            if fault == "extra":
                raw["path"] = "/untrusted"
            if fault == "evidence":
                pick["evidence_ids"] = ["absent"]
            if fault == "effect":
                pick["transition"] = "fade"
            if fault == "caption":
                raw["caption"] = "unauthorized"
            if fault in ("shell", "file"):
                pick["explanation"] = "ls /tmp" if fault == "shell" else "/tmp/file"
            if fault == "origin":
                raw["origin"] = "gemini"
            return raw

    result = make(b, Invalid())
    assert result.planner == "deterministic" and result.decisions == make(b).decisions
    assert any("rejected" in w for w in result.warnings)


def test_valid_fixture_intent(b):
    result = make(b, FixtureIntent())
    assert result.planner == "mock_assisted" and result.decisions[0].candidate_id == b.sources[-1].candidates[-1].id


@pytest.mark.parametrize(
    "corruption", ["range", "start", "music", "evidence", "caption", "id", "binding", "duration", "audio"]
)
def test_independent_draft_validation(b, corruption):
    a = make(b, caption="OK", include_music=True)
    s = a.decisions[0]
    if corruption == "range":
        s.src_out += 1
    if corruption == "start":
        s.start = 5
    if corruption == "music":
        a.music.asset_id = b.inputs.references[0]
    if corruption == "evidence":
        s.evidence_ids.append("bogus")
    if corruption == "caption":
        a.caption.text = "No"
    if corruption == "id":
        a.decisions[-1].id = s.id
    if corruption == "binding":
        a.profile_id = "a" * 64
    if corruption == "duration":
        a.actual_frames += 1
    if corruption == "audio":
        s.audio.mute = True
    with pytest.raises(Problem):
        transaction(b, a)
