"""Deterministic half of step 3: turn a draft (from Gemini or the heuristic)
into a beat-snapped EditPlan with captions and a style-match checklist.

The model decides *what* to show and *why*; this code decides *exactly when*.
Every cut lands on the music's beat grid, so 'cuts on beat' is guaranteed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..media import on_beat_pct
from ..schemas import (
    Caption,
    ClipInfo,
    DraftSegment,
    EditPlan,
    EditPlanDraft,
    Segment,
    StyleCheck,
    StyleMatch,
    StyleProfile,
)

MAX_BEATS = 8


@dataclass
class MusicChoice:
    name: str | None
    bpm: float
    first_beat: float = 0.0


@dataclass
class Targets:
    beat_len: float
    target_beats: int
    shot_beats: int  # beats per shot that best matches the reference pacing

    @property
    def target_sec(self) -> float:
        return self.target_beats * self.beat_len


def compute_targets(style: StyleProfile, music: MusicChoice, min_sec: float, max_sec: float,
                    total_clip_sec: float) -> Targets:
    beat_len = 60.0 / music.bpm
    want = style.avg_duration_sec or 18.0
    want = min(max(want, min_sec), max_sec, max(min_sec, total_clip_sec * 0.8))
    bars = max(2, round(want / (beat_len * 4)))
    shot_beats = max(1, min(MAX_BEATS, round(style.avg_shot_sec / beat_len)))
    return Targets(beat_len=beat_len, target_beats=bars * 4, shot_beats=shot_beats)


def _place(clip: ClipInfo, in_sec: float, beats: int, beat_len: float) -> tuple[float, int]:
    """Clamp a segment inside its clip. Returns (in_point, beats)."""
    max_beats = max(1, int(clip.duration_sec / beat_len))
    beats = max(1, min(beats, max_beats, MAX_BEATS))
    seg = beats * beat_len
    in_sec = min(max(0.0, in_sec), max(0.0, clip.duration_sec - seg - 0.02))
    return round(in_sec, 3), beats


def build_plan(draft: EditPlanDraft, clips: list[ClipInfo], style: StyleProfile, music: MusicChoice,
               targets: Targets, planner: str, fill: list[DraftSegment] | None = None) -> EditPlan:
    by_name = {c.clip: c for c in clips}
    beat_len, goal = targets.beat_len, targets.target_beats

    segs: list[Segment] = []
    beat_pos = 0
    candidates = [d for d in draft.segments if d.clip in by_name] + list(fill or [])
    for d in candidates:
        if beat_pos >= goal:
            break
        if segs and segs[-1].clip == d.clip:  # no back-to-back repeats
            continue
        in_sec, beats = _place(by_name[d.clip], d.in_sec, d.beats, beat_len)
        beats = min(beats, goal - beat_pos)
        segs.append(Segment(order=len(segs) + 1, clip=d.clip, **{"in": in_sec},
                            out=round(in_sec + beats * beat_len, 3), on_beat=beat_pos,
                            reason=d.reason.strip(), timeline_start=round(beat_pos * beat_len, 3),
                            beats=beats))
        beat_pos += beats
    if not segs:
        raise ValueError("Draft produced no usable segments")

    total = round(beat_pos * beat_len, 3)
    captions = _captions(draft, segs, total, style)
    plan = EditPlan(music=music.name, bpm=round(music.bpm, 2), music_offset=round(music.first_beat, 3),
                    total_sec=total, segments=segs, captions=captions, caption_style=style.captions,
                    style_match=StyleMatch(avg_shot_sec=0, cuts_on_beat_pct=0), planner=planner)
    plan.style_match = style_match(plan, style, clips)
    return plan


def _captions(draft: EditPlanDraft, segs: list[Segment], total: float, style: StyleProfile) -> list[Caption]:
    if style.captions.per_10s <= 0 or style.captions.style.lower() in ("none", "no captions"):
        return []
    budget = max(1, round(style.captions.per_10s * total / 10))
    out: list[Caption] = []
    last_end = 0.0
    for c in sorted(draft.captions, key=lambda c: c.at_segment):
        if len(out) >= budget or not c.text.strip():
            continue
        i = min(max(0, c.at_segment), len(segs) - 1)
        j = min(len(segs), i + max(1, min(c.span_segments, 4)))
        start = max(segs[i].timeline_start, last_end)
        end = segs[j].timeline_start if j < len(segs) else total
        end = min(end, start + 3.0)
        if end - start < 0.5:
            continue
        out.append(Caption(text=c.text.strip(), start=round(start, 3), end=round(end, 3)))
        last_end = end
    return out


def style_match(plan: EditPlan, style: StyleProfile, clips: list[ClipInfo]) -> StyleMatch:
    segs = plan.segments
    avg_shot = plan.total_sec / len(segs)
    beat_len = 60.0 / plan.bpm
    grid = np.arange(0, plan.total_sec + beat_len, beat_len)
    cut_times = [s.timeline_start for s in segs[1:]]
    on_beat = on_beat_pct(cut_times, grid, 80) if cut_times else 100.0
    cuts_per_10s = (len(segs) - 1) / plan.total_sec * 10
    caps_per_10s = len(plan.captions) / plan.total_sec * 10
    hooks = {c.clip: c.hook_score for c in clips}
    first_hook = hooks.get(segs[0].clip, 0)
    best_hook = max(hooks.values()) if hooks else 0

    def pct(v: float | None) -> str:
        return "n/a" if v is None else f"{v:.0f}%"

    checks = [
        StyleCheck(label="Average shot length", reference=f"{style.avg_shot_sec:.2f}s",
                   output=f"{avg_shot:.2f}s",
                   passed=abs(avg_shot - style.avg_shot_sec) <= max(0.3 * style.avg_shot_sec, beat_len / 2)),
        StyleCheck(label="Cuts per 10 seconds", reference=f"{style.cuts_per_10s:.1f}",
                   output=f"{cuts_per_10s:.1f}",
                   passed=abs(cuts_per_10s - style.cuts_per_10s) <= max(2.0, 0.3 * style.cuts_per_10s)),
        StyleCheck(label="Cuts on the beat", reference=pct(style.cuts_on_beat_pct), output=pct(on_beat),
                   passed=(on_beat or 0) >= min(90.0, (style.cuts_on_beat_pct or 0))),
        StyleCheck(label="Tempo", reference="n/a" if style.bpm is None else f"{style.bpm:.0f} BPM",
                   output=f"{plan.bpm:.0f} BPM" + (f" ({plan.music})" if plan.music else ""),
                   passed=style.bpm is None or _tempo_close(style.bpm, plan.bpm)),
        StyleCheck(label="Hook in the first second", reference=style.hook,
                   output=f"{segs[0].clip} (hook {first_hook}/10) at 0.0s",
                   passed=first_hook >= best_hook - 1),
        StyleCheck(label="Captions per 10 seconds",
                   reference=f"{style.captions.per_10s:g} ({style.captions.style}, {style.captions.position})",
                   output=f"{caps_per_10s:.1f}",
                   passed=abs(caps_per_10s - style.captions.per_10s) <= 1.5),
    ]
    return StyleMatch(avg_shot_sec=round(avg_shot, 2), cuts_on_beat_pct=on_beat or 0.0, checks=checks)


def _tempo_close(a: float, b: float) -> bool:
    return min(abs(a - b), abs(a * 2 - b), abs(a / 2 - b)) <= 0.1 * max(a, b)


def summarize_for_prompt(targets: Targets) -> dict:
    return {
        "beat_len_sec": round(targets.beat_len, 4),
        "target_total_beats": targets.target_beats,
        "target_total_sec": round(targets.target_sec, 2),
        "suggested_beats_per_shot": targets.shot_beats,
        "approx_segments": math.ceil(targets.target_beats / targets.shot_beats),
    }
