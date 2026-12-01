import numpy as np
import pytest

from audio_continuity import joins
from cutback.v2.analysis import measure
from music_alignment import alignment
from music_intelligence_benchmark import author, fixtures, score
from shot_scheduling_benchmark import Case, evaluate


@pytest.mark.parametrize("name,times,bpm", list(fixtures()), ids=[c[0] for c in fixtures()])
def test_observed_pulse_positions(tmp_path, name, times, bpm):
    path = tmp_path / "fixture.wav"
    seconds = author(path, name, times)
    sound = measure.audio(path, 30 * seconds)
    result = measure.rhythm(sound, seconds)
    if bpm:
        matched = score(result.beat_seconds, times)
        assert matched["precision"] == matched["recall"] == 1
        assert matched["max_error_ms"] < 15
        assert abs(result.tempo_bpm - bpm) < 1
    else:
        assert result.timing_origin == "unknown" and result.beat_seconds == [] and result.tempo_bpm is None


def test_offset_and_exhaustion():
    lane = dict(asset_id="m", mute=False, gain_milli=300, src_in=6)
    evidence = dict(asset_id="m", timing_origin="detected", duration_seconds=4, beat_frames=[4, 36, 66, 119])
    cuts = list(range(30, 360, 30))
    obs = alignment(cuts, 360, lane, evidence, [36, 96])
    assert obs == dict(
        total_cuts=11,
        active_frames=114,
        active_cuts=3,
        outside_cuts=8,
        near_detected=2,
        without_detected=1,
        near_authored=2,
        without_authored=1,
    )
    for silent in (None, dict(lane, mute=True), dict(lane, gain_milli=0), dict(lane, src_in=120)):
        obs = alignment(cuts, 360, silent, evidence, [36])
        assert obs["near_detected"] is obs["near_authored"] is None and obs["outside_cuts"] == 11
    unknown = alignment(cuts, 360, lane, dict(evidence, timing_origin="unknown"), [36])
    assert unknown["near_detected"] is None and unknown["near_authored"] == 1
    assert alignment(cuts, 360, lane, None)["active_cuts"] is None


def test_rhythm_preserves_budget_and_reaches_authored_accents():
    case = Case(
        "rhythm", 360, (27,), options={"include_music": True, "align_pulses": True}, pulses=tuple(range(8, 120, 15))
    )
    report = evaluate(case)
    assert report["actual"] == 360 and report["pulse_distances"] == [0, 0, 0, 0]


def test_low_energy_and_phase_discontinuities():
    # Opposite phase at a waveform extremum gives a known 1.6 sample jump.
    t = np.arange(1600) / 48000
    left = (0.8 * np.cos(2 * np.pi * 300 * t)).astype("float32")
    stereo = np.repeat(np.concatenate([left, -left, np.zeros_like(left)])[:, None], 2, axis=1)
    seq = [dict(start=f, asset_id=str(f)) for f in range(3)]
    a, b = joins(stereo, seq)
    assert abs(a["jump"] - 1.6) < 0.001 and abs(b["jump"] - 0.8) < 0.001 and b["rms_after"] == 0
    active = measure.activity(stereo[::4], 3)
    assert [(i.src_in, i.src_out) for i in active] == [(0, 2)]
    # A local 5 ms envelope prototype changes samples on both sides of the join.
    stereo[1360:1600] *= np.linspace(1, 0, 240)[:, None]
    stereo[1600:1840] *= np.linspace(0, 1, 240)[:, None]
    assert joins(stereo, seq)[0]["jump"] == 0


def test_both_evaluators_use_only_three_audible_cuts():
    from types import SimpleNamespace

    from cutback.v2.planning.contracts import Generate, Preferences
    from cutback.v2.planning.planner import plan
    from editorial_evaluation import measure_timeline
    from first_cut_evaluation import metrics
    from shot_scheduling_benchmark import fixture

    bundle = fixture(Case("clock", 360, (30,), pulses=(30, 60, 90)))
    pref = Preferences(duration_frames=360, include_music=True)
    req = Generate(bundle_id=bundle.bundle_id, analysis_id="authored", base_revision=1, preferences=pref)
    draft = plan(bundle, req, "review").model_dump()
    # The two disjoint 240-frame sources supply twelve 30-frame shots.
    bundle = bundle.model_dump()
    manifest = SimpleNamespace(
        assets=[
            *(
                SimpleNamespace(path=s["metadata"]["label"], role="original", sha256=s["original_sha256"])
                for s in bundle["sources"]
            ),
            *(SimpleNamespace(path=r["metadata"]["label"], role="reference") for r in bundle["profile"]["references"]),
        ],
        reference_preference="blend",
        pace="reference",
        target_frames=360,
        source_audio="retain",
        source_gain_milli=1000,
        music=SimpleNamespace(include=True, offset_frames=0, gain_milli=300),
    )
    doc = dict(
        workspace_id=bundle["workspace_id"],
        project_id=bundle["project_id"],
        sequence=draft["decisions"],
        music=draft["music"],
        captions=[],
    )
    ground = [30, 60, 89]
    expected = dict(
        total_cuts=11,
        active_frames=120,
        active_cuts=3,
        outside_cuts=8,
        near_detected=3,
        without_detected=0,
        near_authored=3,
        without_authored=0,
    )
    assert metrics(bundle, draft, ground)["music_alignment"] == expected
    assert measure_timeline(manifest, bundle, doc, ground)["music_alignment"] == expected
