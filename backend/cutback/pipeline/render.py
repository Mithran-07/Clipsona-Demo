"""Step 4: edit_plan.json + clips + music -> out/final.mp4 with a single ffmpeg call."""

from __future__ import annotations

import logging
from pathlib import Path

from ..config import Settings
from ..media import run
from ..schemas import EditPlan
from .captions import render_caption_png

log = logging.getLogger("cutback.render")


def render(plan: EditPlan, clips_dir: Path, music_path: Path | None, work_dir: Path,
           dst: Path, settings: Settings) -> Path:
    W, H, FPS = settings.render_width, settings.render_height, settings.render_fps
    total = plan.total_sec
    cmd: list[str] = ["ffmpeg", "-y", "-v", "error"]
    filters: list[str] = []

    # 1) one input per segment, trimmed at the input (fast seek) and normalised
    for i, seg in enumerate(plan.segments):
        dur = seg.out - seg.in_
        cmd += ["-ss", f"{seg.in_:.3f}", "-t", f"{dur + 0.1:.3f}", "-i", str(clips_dir / seg.clip)]
        filters.append(
            f"[{i}:v]trim=duration={dur:.4f},setpts=PTS-STARTPTS,"
            f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
            f"fps={FPS},setsar=1,format=yuv420p[v{i}]"
        )
    n = len(plan.segments)
    filters.append("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[vc]")

    # 2) caption overlays
    last = "vc"
    idx = n
    for k, cap in enumerate(plan.captions):
        png = render_caption_png(cap, plan.caption_style, W, H, settings.caption_font,
                                 work_dir / "captions" / f"cap_{k:02d}.png")
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{total:.3f}", "-i", str(png)]
        filters.append(f"[{last}][{idx}:v]overlay=0:0:enable='between(t,{cap.start:.3f},{cap.end:.3f})'[c{k}]")
        last = f"c{k}"
        idx += 1

    # 3) music, starting at beat 0 of the track so cuts line up with the beats
    fade_st = max(0.0, total - 0.6)
    if music_path and music_path.exists():
        cmd += ["-ss", f"{plan.music_offset:.3f}", "-i", str(music_path)]
        filters.append(f"[{idx}:a]apad,atrim=duration={total:.3f},afade=t=in:d=0.05,"
                       f"afade=t=out:st={fade_st:.3f}:d=0.6,asetpts=N/SR/TB[aout]")
    else:
        cmd += ["-f", "lavfi", "-t", f"{total:.3f}", "-i", "anullsrc=r=44100:cl=stereo"]
        filters.append(f"[{idx}:a]atrim=duration={total:.3f}[aout]")

    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".part.mp4")
    cmd += ["-filter_complex", ";".join(filters), "-map", f"[{last}]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.3f}", "-movflags", "+faststart", str(tmp)]
    (work_dir / "render_cmd.txt").write_text(" ".join(cmd))
    run(cmd, timeout=900)
    tmp.replace(dst)
    return dst
