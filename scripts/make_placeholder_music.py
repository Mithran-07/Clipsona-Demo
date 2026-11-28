"""Create two placeholder drum loops (124 and 95 BPM) in assets/music.

Swap these for real royalty-free tracks before the demo; any .mp3/.m4a/.wav in
assets/music is picked up automatically and BPM-matched to the style profile.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _synth import drum_loop, write_wav  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MUSIC = ROOT / "assets" / "music"


def main() -> None:
    MUSIC.mkdir(parents=True, exist_ok=True)
    for bpm in (124, 95):
        dst = MUSIC / f"placeholder_{bpm}bpm.m4a"
        if dst.exists():
            print(f"exists  {dst.relative_to(ROOT)}")
            continue
        with tempfile.TemporaryDirectory() as tmp:
            wav = write_wav(Path(tmp) / "loop.wav", drum_loop(bpm, 75, seed=bpm))
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(wav), "-c:a", "aac", "-b:a", "160k", str(dst)], check=True)
        print(f"created {dst.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
