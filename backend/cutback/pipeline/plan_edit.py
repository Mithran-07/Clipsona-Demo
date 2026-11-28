"""Step 3: style profile + clip analysis -> edit_plan.json

Gemini drafts the edit (which clip, where to start, how many beats, and why).
plan_core snaps it to the music's beat grid and scores it against the style.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from .. import gemini, jobs
from ..config import Settings
from ..media import AUDIO_EXTS, MediaError, analyze_track, choose_track, music_library
from ..schemas import ClipInfo, EditPlan, EditPlanDraft, StyleProfile
from .heuristic import heuristic_draft
from .plan_core import MusicChoice, Targets, build_plan, compute_targets, summarize_for_prompt

log = logging.getLogger("cutback.plan")

SYSTEM = """You are the editor of a short vertical reel. You are given the creator's STYLE PROFILE \
(learned from their own reels), a log of the RAW CLIPS, and the MUSIC BEAT GRID. Draft an edit that \
feels like the creator made it.

Rules:
- Segment 1 must be the clip with the strongest hook, starting at its best moment, to match the profile's hook.
- Lengths are whole beats. Aim for about `suggested_beats_per_shot` beats per segment so the average shot \
length matches the profile; vary it a little (e.g. hold a great moment for double length) like a human editor.
- The segment beats must add up to `target_total_beats`.
- `in_sec` is where the segment starts inside its clip; keep in_sec + beats*beat_len_sec within the clip's duration. \
Prefer each clip's best moment, and use different parts of a clip when you reuse it.
- Never put the same clip twice in a row. Use most of the clips; favour higher hook_score and better quality.
- `reason`: one short sentence per segment that ties the choice to something specific in the style profile \
(hook, pacing, beat, caption style) or the clip log. This is shown to the audience.
- Captions: write about captions.per_10s * target_total_sec / 10 captions in the profile's caption style \
(e.g. 'short bold' = 1-4 punchy words). Make them read like the creator's voice, about what is on screen. \
`at_segment` is the 0-based segment index where a caption appears.
"""


def choose_music(job_id: str, style: StyleProfile, s: Settings) -> tuple[MusicChoice, Path | None]:
    uploads = [p for p in jobs.list_media(job_id, "music") if p.suffix.lower() in AUDIO_EXTS]
    if uploads:
        try:
            t = analyze_track(uploads[0], jobs.job_dir(job_id) / "work")
            return MusicChoice(t.path.name, t.bpm, t.first_beat), t.path
        except MediaError as e:
            jobs.add_warning(job_id, f"Uploaded music skipped: {e}")
    track = choose_track(music_library(s.music_path), style.bpm)
    if track:
        return MusicChoice(track.path.name, track.bpm, track.first_beat), track.path
    jobs.add_warning(job_id, "No music found in assets/music; rendering silent on the reference tempo")
    return MusicChoice(None, style.bpm or 120.0, 0.0), None


def resolve_music_path(job_id: str, name: str | None, s: Settings) -> Path | None:
    if not name:
        return None
    for p in (jobs.job_dir(job_id) / "music" / name, s.music_path / name):
        if p.exists():
            return p
    return None


def _gemini_draft(style: StyleProfile, clips: list[ClipInfo], targets: Targets, s: Settings) -> EditPlanDraft:
    payload = {
        "style_profile": style.model_dump(exclude={"per_reference"}),
        "raw_clips": [c.model_dump() for c in clips],
        "music_beat_grid": summarize_for_prompt(targets),
    }
    contents = [json.dumps(payload, indent=1), "Draft the edit plan."]
    return gemini.generate_json(contents, EditPlanDraft, model=s.planner_model, system=SYSTEM, temperature=0.6)


def _check_draft(draft: EditPlanDraft, clips: list[ClipInfo]) -> None:
    names = {c.clip for c in clips}
    valid = [d for d in draft.segments if d.clip in names]
    if len(valid) < max(2, 0.6 * len(draft.segments)):
        bad = sorted({d.clip for d in draft.segments if d.clip not in names})[:5]
        raise gemini.GeminiError(f"Draft used unknown clip names {bad}; valid names: {sorted(names)}")


def plan_edit(job_id: str, style: StyleProfile, clips: list[ClipInfo], s: Settings) -> EditPlan:
    music, _ = choose_music(job_id, style, s)
    if style.bpm is None:
        style = style.model_copy(update={"bpm": music.bpm, "bpm_source": "music_track"})
    targets = compute_targets(style, music, s.target_min_sec, s.target_max_sec,
                              sum(c.duration_sec for c in clips))
    fallback = heuristic_draft(clips, style, targets)

    plan: EditPlan | None = None
    if gemini.available():
        try:
            draft = _gemini_draft(style, clips, targets, s)
            _check_draft(draft, clips)
            plan = build_plan(draft, clips, style, music, targets, "gemini", fill=fallback.segments)
        except (gemini.GeminiError, ValueError) as e:
            log.warning("Planner fallback: %s", e)
            jobs.add_warning(job_id, f"Edit plan used the heuristic planner (Gemini: {str(e)[:160]})")
    if plan is None:
        plan = build_plan(fallback, clips, style, music, targets, "mock" if s.cutback_mock else "heuristic")

    jobs.write_out(job_id, "edit_plan", plan)
    return plan
