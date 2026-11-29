"""Runs the four steps for a job and keeps status.json up to date."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import TypeVar

from .. import jobs
from ..config import get_settings
from ..schemas import StyleProfile
from .analyze_clips import analyze_clips, load_clip_analysis
from .learn_style import learn_style
from .plan_edit import plan_edit, resolve_music_path
from .render import render
from .voiceover import add_voiceover

log = logging.getLogger("cutback.runner")
T = TypeVar("T")


def _timed(job_id: str, step: str, fn: Callable[..., T], *args) -> T:
    t0 = time.time()
    try:
        return fn(*args)
    finally:
        jobs.add_timing(job_id, step, time.time() - t0)


def run_job(job_id: str, reuse_clip_analysis: bool = False) -> None:
    s = get_settings()
    t0 = time.time()
    try:
        if not s.cutback_mock and not s.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is not set. Add it to .env.local, or set CUTBACK_MOCK=1 to run without it.")
        jobs.write_status(job_id, status="learning", started=t0)
        # Steps 1 and 2 don't depend on each other: run them side by side.
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_style = pool.submit(_timed, job_id, "learn", learn_style, job_id, s)
            f_clips = None if reuse_clip_analysis else pool.submit(_timed, job_id, "analyze", analyze_clips, job_id, s)
            style: StyleProfile = f_style.result()
            if f_clips is not None and not f_clips.done():
                jobs.write_status(job_id, status="analyzing")
            clips = f_clips.result() if f_clips is not None else load_clip_analysis(job_id)
        if not clips:
            raise ValueError("No clip analysis available")

        jobs.write_status(job_id, status="planning")
        plan = _timed(job_id, "plan", plan_edit, job_id, style, clips, s)

        jobs.write_status(job_id, status="rendering")
        d = jobs.job_dir(job_id)
        _timed(job_id, "render", render, plan, d / "clips", resolve_music_path(job_id, plan.music, s),
               d / "work", jobs.final_video(job_id), s)

        # Step 5 never fails the job: without it the music-only reel is still delivered.
        jobs.write_status(job_id, status="voicing")
        try:
            _timed(job_id, "voice", add_voiceover, job_id, style, clips, plan, s)
        except Exception as e:
            log.exception("Voiceover failed for job %s", job_id)
            jobs.add_warning(job_id, f"Voiceover skipped: {type(e).__name__}: {str(e)[:160]}")

        jobs.write_status(job_id, status="done", finished=time.time())
        jobs.add_timing(job_id, "total", time.time() - t0)
    except Exception as e:  # surface every failure to the UI
        log.exception("Job %s failed", job_id)
        jobs.write_status(job_id, status="error", error=f"{type(e).__name__}: {str(e)[:600]}")
