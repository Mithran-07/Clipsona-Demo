"""Fallback planner: no model, just the style numbers and clip hook scores.

Used when Gemini fails twice, and in mock mode. It always produces a valid,
renderable draft so the demo never dead-ends.
"""

from __future__ import annotations

from ..schemas import ClipInfo, DraftCaption, DraftSegment, EditPlanDraft, StyleProfile
from .plan_core import Targets

_STOP = {"the", "a", "an", "to", "of", "on", "in", "at", "and", "with", "for", "toward", "from"}


def heuristic_draft(clips: list[ClipInfo], style: StyleProfile, targets: Targets) -> EditPlanDraft:
    ranked = sorted(clips, key=lambda c: (-c.hook_score, c.clip))
    cursor = {c.clip: c.best_moment[0] for c in clips}
    beat_len, n = targets.beat_len, targets.shot_beats
    segs: list[DraftSegment] = []
    beats_used = 0
    i = 0
    while beats_used < targets.target_beats and i < 200:
        clip = ranked[0] if i == 0 else ranked[1 + (i - 1) % max(1, len(ranked) - 1)] if len(ranked) > 1 else ranked[0]
        # give strong clips a little extra screen time every few cuts
        beats = n * 2 if (i % 5 == 4 and clip.hook_score >= 7 and n <= 2) else n
        dur = beats * beat_len
        start = cursor[clip.clip]
        if start + dur > clip.duration_sec:
            start = max(0.0, min(clip.best_moment[0], clip.duration_sec - dur))
        cursor[clip.clip] = start + dur
        if i == 0:
            reason = f"Highest hook score ({clip.hook_score}/10) opens the reel, matching '{style.hook}'"
        elif clip.hook_score >= 7:
            reason = f"{clip.description}: high-energy moment, {beats}-beat cut keeps the {style.avg_shot_sec:.1f}s pacing"
        else:
            reason = f"{clip.description}: {beats}-beat cut on the beat, keeps the {style.avg_shot_sec:.1f}s average shot"
        segs.append(DraftSegment(clip=clip.clip, in_sec=round(start, 3), beats=beats, reason=reason))
        beats_used += beats
        i += 1

    n_caps = max(1, round(style.captions.per_10s * targets.target_sec / 10))
    step = max(1, len(segs) // n_caps)
    by_name = {c.clip: c for c in clips}
    caps = []
    for k in range(n_caps):
        at = k * step
        if at >= len(segs):
            break
        words = by_name[segs[at].clip].description.replace(",", "").split()[:3]
        while len(words) > 1 and words[-1].lower() in _STOP:
            words.pop()
        caps.append(DraftCaption(text=" ".join(words), at_segment=at, span_segments=max(1, min(3, step))))
    return EditPlanDraft(segments=segs, captions=caps)
