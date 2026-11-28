"""Step 1: reference reels -> style_profile.json

Numbers (shot length, cut rate, BPM, cuts on beat) come from code.
The 'feel' (hook, caption style, summary) comes from Gemini watching the reels.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field
from scenedetect import ContentDetector, detect

from .. import gemini, jobs
from ..config import SAMPLES_DIR, Settings
from ..media import analyze_beats, extract_audio, make_proxy, on_beat_pct, probe
from ..schemas import CaptionStyle, ReferenceStats, StyleProfile

log = logging.getLogger("cutback.learn")

SYSTEM = (
    "You are a senior short-form video editor. You study a creator's reference reels and describe "
    "their editing style precisely so another editor can copy it. Measured numbers are given to you "
    "as facts: do not contradict them. Be concrete and brief."
)


class StyleFeel(BaseModel):
    hook: str = Field(description="One short sentence: how the first 1-2 seconds grab attention, e.g. 'Action shot in the first second, no intro'")
    caption_style: str = Field(description="2-4 words for on-screen text style, e.g. 'short bold', 'lowercase subtitles', 'all caps punchy', or 'none'")
    caption_position: Literal["top", "center", "bottom"]
    captions_per_10s: float = Field(description="How many distinct on-screen captions appear per 10 seconds (0 if none)")
    summary: str = Field(description="One line, max 12 words, combining pacing, hook and captions")


def reference_stats(path: Path, work: Path, s: Settings) -> ReferenceStats:
    info = probe(path)
    scenes = detect(str(path), ContentDetector(threshold=s.scene_threshold))
    cuts = [sc[0].get_seconds() for sc in scenes[1:]]
    shots = max(1, len(scenes))
    bpm, pct = None, None
    wav = work / f"{path.stem}.wav"
    if extract_audio(path, wav):
        bpm, beats = analyze_beats(wav)
        if bpm is not None:
            pct = on_beat_pct(cuts, beats, s.beat_tolerance_ms)
    dur = info.duration or 0.001
    return ReferenceStats(name=path.name, duration_sec=round(dur, 2), shots=shots,
                          avg_shot_sec=round(dur / shots, 2), cuts_per_10s=round(len(cuts) / dur * 10, 1),
                          bpm=bpm, cuts_on_beat_pct=pct)


def _mean(vals: list[float | None]) -> float | None:
    v = [x for x in vals if x is not None]
    return round(float(np.mean(v)), 2) if v else None


def _feel_from_gemini(refs: list[Path], stats: list[ReferenceStats], proxies: Path, s: Settings) -> StyleFeel:
    contents: list = []
    for ref, st in zip(refs, stats, strict=False):
        contents.append(
            f"Reference reel {st.name}: {st.duration_sec}s, {st.shots} shots, average shot {st.avg_shot_sec}s, "
            f"{st.cuts_per_10s} cuts per 10s, music {st.bpm or 'unknown'} BPM, "
            f"{st.cuts_on_beat_pct if st.cuts_on_beat_pct is not None else 'unknown'}% of cuts on the beat."
        )
        contents.append(gemini.video_part(make_proxy(ref, proxies / ref.name, s.proxy_height)))
    contents.append(
        "Describe this creator's shared editing style across the reels: the hook, the on-screen caption style, "
        "where captions sit, how often they appear, and a one-line summary."
    )
    return gemini.generate_json(contents, StyleFeel, system=SYSTEM, temperature=0.3)


def _fallback_feel(avg_shot: float) -> StyleFeel:
    pace = "Fast" if avg_shot < 1.2 else "Medium" if avg_shot < 2.5 else "Slow"
    return StyleFeel(hook="Opens straight into the action", caption_style="short bold",
                     caption_position="center", captions_per_10s=2,
                     summary=f"{pace} cuts around {avg_shot:.1f}s, action-first hook")


def learn_style(job_id: str, s: Settings) -> StyleProfile:
    d = jobs.job_dir(job_id)
    refs = jobs.list_media(job_id, "refs")
    if not refs:
        raise ValueError("No reference reels uploaded")
    stats = [reference_stats(r, d / "work", s) for r in refs]
    avg_shot = _mean([x.avg_shot_sec for x in stats]) or 1.0

    if gemini.available():
        try:
            feel = _feel_from_gemini(refs, stats, d / "proxies", s)
        except gemini.GeminiError as e:
            log.warning("Style feel fallback: %s", e)
            jobs.add_warning(job_id, f"Style 'feel' used a fallback (Gemini: {str(e)[:160]})")
            feel = _fallback_feel(avg_shot)
    else:  # mock mode: canned hook/captions from the sample, summary built from the measured numbers
        sample = json.loads((SAMPLES_DIR / "style_profile.json").read_text())
        on_beat = _mean([x.cuts_on_beat_pct for x in stats])
        pace = _fallback_feel(avg_shot).summary.split(" cuts")[0]
        synced = "beat-synced " if (on_beat or 0) >= 60 else ""
        feel = StyleFeel(hook=sample["hook"], caption_style=sample["captions"]["style"],
                         caption_position=sample["captions"]["position"],
                         captions_per_10s=sample["captions"]["per_10s"],
                         summary=f"{pace} {synced}cuts (~{avg_shot:.1f}s), action-first hook, short bold captions")

    bpm = _mean([x.bpm for x in stats])
    profile = StyleProfile(
        avg_shot_sec=avg_shot,
        cuts_per_10s=_mean([x.cuts_per_10s for x in stats]) or 0,
        bpm=bpm,
        cuts_on_beat_pct=_mean([x.cuts_on_beat_pct for x in stats]),
        hook=feel.hook,
        captions=CaptionStyle(style=feel.caption_style, position=feel.caption_position,
                              per_10s=max(0.0, round(feel.captions_per_10s, 1))),
        summary=feel.summary,
        avg_duration_sec=_mean([x.duration_sec for x in stats]) or 0,
        bpm_source="reference_audio" if bpm else "unknown",
        per_reference=stats,
    )
    jobs.write_out(job_id, "style_profile", profile)
    return profile
