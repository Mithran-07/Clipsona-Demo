"""ffmpeg/ffprobe helpers, audio beat analysis and the music library."""

from __future__ import annotations

import json
import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

log = logging.getLogger("cutback.media")

VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}


class MediaError(RuntimeError):
    pass


def run(cmd: list[str], timeout: int = 600) -> str:
    """Run a command, raise MediaError with the tail of stderr on failure."""
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        tail = "\n".join(proc.stderr.strip().splitlines()[-12:])
        raise MediaError(f"{cmd[0]} failed ({proc.returncode}):\n{tail}")
    return proc.stdout


@dataclass
class ProbeInfo:
    duration: float
    width: int
    height: int
    has_audio: bool


def probe(path: Path) -> ProbeInfo:
    out = run(["ffprobe", "-v", "error", "-show_entries",
               "format=duration:stream=codec_type,width,height", "-of", "json", str(path)])
    data = json.loads(out)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    return ProbeInfo(
        duration=float(data.get("format", {}).get("duration") or 0.0),
        width=int(video.get("width") or 0),
        height=int(video.get("height") or 0),
        has_audio=any(s.get("codec_type") == "audio" for s in streams),
    )


def make_proxy(src: Path, dst: Path, height: int = 640) -> Path:
    """Small 9:16-ish H.264 copy for Gemini: fast to upload, cheap to watch."""
    if dst.exists():
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
         "-vf", f"scale=-2:{height}", "-r", "24",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "30",
         "-c:a", "aac", "-b:a", "64k", "-ac", "1",
         "-movflags", "+faststart", str(dst)])
    return dst


def extract_audio(src: Path, dst_wav: Path) -> bool:
    """Mono 22.05 kHz WAV for librosa. Returns False if the file has no audio."""
    if not probe(src).has_audio:
        return False
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "22050", str(dst_wav)])
    return True


def analyze_beats(audio_path: Path) -> tuple[float | None, np.ndarray]:
    """Return (bpm, beat_times_sec). bpm is None when no steady beat is found."""
    import librosa  # slow import, keep it local

    y, sr = librosa.load(str(audio_path), sr=22050, mono=True)
    if y.size == 0 or float(np.max(np.abs(y))) < 1e-4:
        return None, np.array([])
    # Track on a kick-focused (low band) onset envelope first: full-band flux is
    # dominated by hi-hats/snares and often locks the grid onto the off-beat.
    for fmax in (250.0, None):
        env = librosa.onset.onset_strength(y=y, sr=sr, fmax=fmax, n_mels=24) if fmax else \
            librosa.onset.onset_strength(y=y, sr=sr)
        tempo, beat_frames = librosa.beat.beat_track(onset_envelope=env, sr=sr, trim=False)
        beats = librosa.frames_to_time(beat_frames, sr=sr)
        bpm = float(np.atleast_1d(tempo)[0])
        if bpm > 0 and len(beats) >= 4:
            return refine_grid(beats, bpm)
    return None, np.array([])


def refine_grid(beats: np.ndarray, bpm: float) -> tuple[float, np.ndarray]:
    """Fit a straight line through the beat times so the grid doesn't drift.

    librosa's tempo is quantised (e.g. 123.0 for a 124 BPM track), which adds up
    to a noticeable offset over a 20 s reel. A least-squares fit of beat time vs
    beat index gives the real period and phase. Returns (bpm, beat_times).
    """
    idx = np.arange(beats.size)
    period, phase = np.polyfit(idx, beats, 1)
    if period <= 0 or abs(60.0 / period - bpm) > bpm * 0.1:
        return round(bpm, 1), beats
    phase = phase % period  # first beat on or after t=0
    n = int((beats[-1] - phase) / period) + 1
    return round(60.0 / period, 2), phase + period * np.arange(n)


def on_beat_pct(cuts: list[float] | np.ndarray, beats: np.ndarray, tolerance_ms: int) -> float | None:
    """Share of cuts that land within tolerance of a beat."""
    cuts = np.asarray(cuts, dtype=float)
    if cuts.size == 0 or beats.size == 0:
        return None
    dist = np.min(np.abs(cuts[:, None] - beats[None, :]), axis=1)
    return round(float(np.mean(dist <= tolerance_ms / 1000.0)) * 100, 1)


# ---------------- Music library ----------------
@dataclass
class Track:
    path: Path
    bpm: float
    first_beat: float
    duration: float


def analyze_track(path: Path, work_dir: Path) -> Track:
    wav = work_dir / f"{path.stem}.wav"
    if path.suffix.lower() == ".wav":
        wav = path
    else:
        extract_audio(path, wav)
    bpm, beats = analyze_beats(wav)
    if bpm is None:
        raise MediaError(f"No steady beat found in {path.name}")
    return Track(path=path, bpm=bpm, first_beat=float(beats[0]) if beats.size else 0.0,
                 duration=probe(path).duration)


def music_library(music_dir: Path) -> list[Track]:
    """All tracks in the music folder, BPM-analysed once and cached in index.json."""
    music_dir.mkdir(parents=True, exist_ok=True)
    index_file = music_dir / "index.json"
    try:
        index = json.loads(index_file.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        index = {}
    tracks, changed = [], False
    for p in sorted(music_dir.iterdir()):
        if p.suffix.lower() not in AUDIO_EXTS or p.name.startswith("."):
            continue
        key = f"{p.name}:{p.stat().st_size}"
        if key not in index:
            try:
                t = analyze_track(p, music_dir / ".cache")
            except MediaError as e:
                log.warning("Skipping music track %s: %s", p.name, e)
                continue
            index[key] = {"bpm": t.bpm, "first_beat": t.first_beat, "duration": t.duration}
            changed = True
        meta = index[key]
        tracks.append(Track(path=p, bpm=meta["bpm"], first_beat=meta["first_beat"], duration=meta["duration"]))
    if changed:
        index_file.write_text(json.dumps(index, indent=2))
    return tracks


def tempo_distance(a: float, b: float) -> float:
    """Distance between tempos, treating half/double time as close."""
    return min(abs(a - b), abs(a * 2 - b), abs(a / 2 - b))


def choose_track(tracks: list[Track], target_bpm: float | None) -> Track | None:
    if not tracks:
        return None
    if target_bpm is None:
        return tracks[0]
    return min(tracks, key=lambda t: tempo_distance(t.bpm, target_bpm))
