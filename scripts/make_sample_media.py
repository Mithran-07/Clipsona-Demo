"""Generate synthetic test media in samples/media/ (no real footage needed).

refs/ref_fast.mp4   ~18 s, a cut every 2 beats at 124 BPM, drum audio
refs/ref_slow.mp4   ~18 s, a cut every 4 beats at 95 BPM, drum audio
clips/clip_01..08   6-9 s raw clips (test patterns with distinct looks)

Gemini will describe these as test patterns. That's fine for smoke tests;
use real reels and clips for the demo.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _synth import drum_loop, write_wav  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "samples" / "media"
SIZE = "540x960"

# lavfi sources with clearly different looks so scene detection sees real cuts
LOOKS = [
    f"testsrc2=size={SIZE}:rate=30",
    f"smptehdbars=size={SIZE}:rate=30",
    f"mandelbrot=size={SIZE}:rate=30",
    f"testsrc2=size={SIZE}:rate=30,hue=h=120:s=2",
    f"rgbtestsrc=size={SIZE}:rate=30",
    f"cellauto=size={SIZE}:rate=30:rule=110",
    f"testsrc2=size={SIZE}:rate=30,hue=h=240:s=2,negate",
    f"life=size={SIZE}:rate=30:mold=10:ratio=0.3:life_color=#ff8800:death_color=#002244",
]
CLIP_DURATIONS = [7.0, 6.0, 8.0, 6.5, 9.0, 7.5, 6.0, 8.5]


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def make_clip(path: Path, look: str, seconds: float, tone_hz: int) -> None:
    ff("-f", "lavfi", "-i", f"{look},format=yuv420p",
       "-f", "lavfi", "-i", f"sine=frequency={tone_hz}:sample_rate=44100",
       "-t", f"{seconds}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
       "-c:a", "aac", "-b:a", "96k", "-shortest", str(path))


def make_ref(path: Path, bpm: int, beats_per_shot: int, seconds: float) -> None:
    shot = beats_per_shot * 60.0 / bpm
    n = int(seconds // shot)
    with tempfile.TemporaryDirectory() as tmp:
        tmpd = Path(tmp)
        parts = []
        for i in range(n):
            p = tmpd / f"s{i:02d}.mp4"
            look = LOOKS[(i * 3) % len(LOOKS)]
            ff("-f", "lavfi", "-i", f"{look},format=yuv420p", "-t", f"{shot:.4f}",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-an", str(p))
            parts.append(p)
        lst = tmpd / "list.txt"
        lst.write_text("".join(f"file '{p}'\n" for p in parts))
        silent = tmpd / "video.mp4"
        ff("-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(silent))
        wav = write_wav(tmpd / "a.wav", drum_loop(bpm, n * shot + 1, seed=bpm))
        ff("-i", str(silent), "-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
           "-c:a", "aac", "-b:a", "128k", "-shortest", str(path))


def main() -> None:
    (OUT / "refs").mkdir(parents=True, exist_ok=True)
    (OUT / "clips").mkdir(parents=True, exist_ok=True)
    make_ref(OUT / "refs" / "ref_fast.mp4", bpm=124, beats_per_shot=2, seconds=18)
    make_ref(OUT / "refs" / "ref_slow.mp4", bpm=95, beats_per_shot=4, seconds=18)
    for i, (look, dur) in enumerate(zip(LOOKS, CLIP_DURATIONS, strict=False), start=1):
        make_clip(OUT / "clips" / f"clip_{i:02d}.mp4", look, dur, 220 + 40 * i)
    print(f"Sample media written to {OUT.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
