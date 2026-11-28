import json

import numpy as np

from cutback.config import SAMPLES_DIR
from cutback.media import on_beat_pct, refine_grid, tempo_distance
from cutback.pipeline.heuristic import heuristic_draft
from cutback.pipeline.plan_core import MusicChoice, build_plan, compute_targets
from cutback.schemas import ClipInfo, DraftSegment, EditPlanDraft, StyleProfile


def _inputs():
    style = StyleProfile.model_validate(json.loads((SAMPLES_DIR / "style_profile.json").read_text()))
    clips = [ClipInfo.model_validate(c) for c in json.loads((SAMPLES_DIR / "clip_analysis.json").read_text())]
    return style, clips


def test_on_beat_pct():
    beats = np.arange(0, 10, 0.5)
    assert on_beat_pct([0.5, 1.02, 1.3], beats, 80) == 66.7
    assert on_beat_pct([], beats, 80) is None


def test_refine_grid_removes_drift():
    true = 0.25 + 0.4839 * np.arange(40)
    noisy = true + np.random.default_rng(0).normal(0, 0.01, true.size)
    bpm, grid = refine_grid(noisy, 123.0)  # librosa-style quantised tempo
    assert abs(bpm - 124.0) < 0.3
    assert abs(grid[39] - true[39]) < 0.03


def test_tempo_distance_half_double():
    assert tempo_distance(62, 124) == 0


def test_plan_snaps_to_beats_and_hits_target():
    style, clips = _inputs()
    music = MusicChoice("x.m4a", 124.0, 0.02)
    t = compute_targets(style, music, 12, 30, sum(c.duration_sec for c in clips))
    plan = build_plan(heuristic_draft(clips, style, t), clips, style, music, t, "heuristic")
    beat = 60 / 124
    assert abs(plan.total_sec - t.target_beats * beat) < 1e-3
    by = {c.clip: c for c in clips}
    for a, b in zip(plan.segments, plan.segments[1:], strict=False):
        assert a.clip != b.clip
    for s in plan.segments:
        assert abs(s.timeline_start / beat - round(s.timeline_start / beat)) < 1e-3
        assert 0 <= s.in_ < s.out <= by[s.clip].duration_sec
    assert plan.style_match.cuts_on_beat_pct == 100.0
    assert plan.segments[0].clip == "clip_03.mp4"  # top hook score first


def test_bad_draft_is_clamped_and_filled():
    style, clips = _inputs()
    music = MusicChoice(None, 120.0)
    t = compute_targets(style, music, 12, 30, 60)
    draft = EditPlanDraft(segments=[
        DraftSegment(clip="clip_03.mp4", in_sec=99, beats=50, reason="too long, out of range"),
        DraftSegment(clip="nope.mp4", in_sec=0, beats=2, reason="unknown"),
    ], captions=[])
    fill = heuristic_draft(clips, style, t).segments
    plan = build_plan(draft, clips, style, music, t, "gemini", fill=fill)
    first = plan.segments[0]
    assert first.clip == "clip_03.mp4" and first.beats <= 8 and first.out <= 8.0
    assert all(s.clip != "nope.mp4" for s in plan.segments)
    assert sum(s.beats for s in plan.segments) == t.target_beats
