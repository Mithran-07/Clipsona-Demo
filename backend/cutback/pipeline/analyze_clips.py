"""Step 2: raw clips -> clip_analysis.json (one Gemini request for all clips)."""

from __future__ import annotations

import json
import logging

from pydantic import BaseModel, Field

from .. import gemini, jobs
from ..config import SAMPLES_DIR, Settings
from ..media import make_proxy, probe
from ..schemas import ClipInfo

log = logging.getLogger("cutback.analyze")

SYSTEM = (
    "You are an assistant editor logging raw footage for a short vertical reel. For each clip, say what "
    "happens, find the single most striking 1-2 second moment, and rate how well it would work as the "
    "opening hook of a reel (1 = dull, 10 = instantly gripping). Use the exact clip filenames given."
)


class ClipNote(BaseModel):
    clip: str = Field(description="Exact filename as given")
    description: str = Field(description="What happens, max 10 words")
    best_start: float = Field(description="Start of the best moment, seconds into the clip")
    best_end: float = Field(description="End of the best moment, seconds into the clip")
    hook_score: int = Field(description="1-10: how well this works as the opening hook")
    quality: str = Field(description="2-4 words on sharpness, light, stability")


class ClipNotes(BaseModel):
    clips: list[ClipNote]


def _clean(note: ClipNote | None, name: str, dur: float) -> ClipInfo:
    if note is None:
        return ClipInfo(clip=name, duration_sec=round(dur, 2), description=name.rsplit(".", 1)[0],
                        best_moment=(round(dur * 0.3, 2), round(min(dur, dur * 0.3 + 1.5), 2)),
                        hook_score=5, quality="unknown")
    a = min(max(0.0, note.best_start), max(0.0, dur - 0.5))
    b = min(max(a + 0.3, note.best_end), dur)
    return ClipInfo(clip=name, duration_sec=round(dur, 2), description=note.description.strip(),
                    best_moment=(round(a, 2), round(b, 2)), hook_score=min(10, max(1, int(note.hook_score))),
                    quality=note.quality.strip())


def _mock_notes(names: list[str], durs: dict[str, float]) -> dict[str, ClipNote]:
    sample = json.loads((SAMPLES_DIR / "clip_analysis.json").read_text())
    out = {}
    for i, name in enumerate(names):
        src = sample[i % len(sample)]
        scale = durs[name] / src["duration_sec"]
        out[name] = ClipNote(clip=name, description=src["description"], best_start=src["best_moment"][0] * scale,
                             best_end=src["best_moment"][1] * scale, hook_score=src["hook_score"], quality=src["quality"])
    return out


def analyze_clips(job_id: str, s: Settings) -> list[ClipInfo]:
    d = jobs.job_dir(job_id)
    clips = jobs.list_media(job_id, "clips")
    if not clips:
        raise ValueError("No raw clips uploaded")
    durs = {c.name: probe(c).duration for c in clips}

    notes: dict[str, ClipNote] = {}
    if gemini.available():
        try:
            contents: list = []
            for c in clips:
                contents.append(f"Clip {c.name} ({durs[c.name]:.1f}s):")
                contents.append(gemini.video_part(make_proxy(c, d / "proxies" / c.name, s.proxy_height)))
            contents.append(f"Log all {len(clips)} clips.")
            result = gemini.generate_json(contents, ClipNotes, system=SYSTEM, temperature=0.2)
            notes = {n.clip: n for n in result.clips if n.clip in durs}
            missing = [n for n in durs if n not in notes]
            if missing:
                jobs.add_warning(job_id, f"Gemini skipped {len(missing)} clip(s); neutral defaults used")
        except gemini.GeminiError as e:
            log.warning("Clip analysis fallback: %s", e)
            jobs.add_warning(job_id, f"Clip analysis used defaults (Gemini: {str(e)[:160]})")
    else:
        notes = _mock_notes([c.name for c in clips], durs)

    infos = [_clean(notes.get(c.name), c.name, durs[c.name]) for c in clips]
    jobs.write_out(job_id, "clip_analysis", infos)
    return infos


def load_clip_analysis(job_id: str) -> list[ClipInfo]:
    data = jobs.read_out(job_id, "clip_analysis") or []
    return [ClipInfo.model_validate(c) for c in data]


