import subprocess
from pathlib import Path

import pytest

from cutback.config import get_settings


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def make_clip(path: Path, seconds: float, hue: int = 0, audio: bool = True) -> Path:
    args = ["-f", "lavfi", "-i", f"testsrc2=size=360x640:rate=30,hue=h={hue},format=yuv420p"]
    if audio:
        args += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100", "-shortest"]
    ff(*args, "-t", str(seconds), "-c:v", "libx264", "-preset", "ultrafast", str(path))
    return path


@pytest.fixture(scope="session")
def media_dir(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("media")
    make_clip(d / "ref_a.mp4", 6, hue=0)
    for i in range(5):
        make_clip(d / f"clip_{i + 1:02d}.mp4", 3 + i * 0.5, hue=i * 60, audio=False)
    from _synth import drum_loop, write_wav
    music = d / "music"
    music.mkdir()
    write_wav(music / "loop_120.wav", drum_loop(120, 40, seed=1))
    return d


@pytest.fixture
def mock_env(tmp_path, monkeypatch, media_dir):
    monkeypatch.setenv("CUTBACK_MOCK", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("JOBS_DIR", str(tmp_path / "jobs"))
    monkeypatch.setenv("MUSIC_DIR", str(media_dir / "music"))
    monkeypatch.setenv("TARGET_MIN_SEC", "6")
    get_settings.cache_clear()
    yield get_settings()
    get_settings.cache_clear()
