"""Author PCM and labels on a sample clock, then evaluate independent one-to-one matches."""

import argparse
import json
import subprocess
import time
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from cutback.v2.analysis import measure

TOLERANCE = 0.035  # seconds, fixed before measuring either algorithm


def fixtures():
    regular = np.arange(0.25, 6.8, 0.5)
    for bpm in (60, 90, 120, 150, 180):
        yield f"regular-{bpm}", np.arange(0.25, 6.8, 60 / bpm), bpm
    yield "offset", regular + 0.137, 120
    yield "irregular", [0.2, 0.63, 0.94, 1.7, 2.8, 3.17, 4.3], None
    yield "syncopated", sorted([*regular, 0.48, 2.48, 4.48]), None
    yield "alternating", regular, 120
    yield "silence-at-ends", regular[3:-3], 120
    yield "constant", [], None
    yield "silence", [], None
    yield "weak", regular, 120
    yield "noise", [], None
    yield "accelerating", np.cumsum(np.linspace(0.65, 0.35, 13)), None
    yield "short", [0.2, 0.7], None
    yield "short-bed", regular[:8], 120
    yield "44100-stereo", regular, 120
    yield "16000-mono", regular, 120


def author(path, name, times):
    rate = {"44100-stereo": 44100, "16000-mono": 16000}.get(name, 48000)
    duration = {"short": 1, "short-bed": 4}.get(name, 7)
    t = np.arange(rate * duration) / rate
    signal = np.zeros_like(t)
    if name == "noise":
        signal = np.random.default_rng(739).normal(0, 0.03, len(t))
    if name == "constant":
        signal = 0.3 * np.sin(2 * np.pi * 440 * t)
    click = np.arange(round(rate * 0.05)) / rate
    for index, onset in enumerate(times):
        amplitude = 0.004 if name == "weak" else 0.035 if name == "alternating" and index % 2 else 0.6
        start = round(onset * rate)
        signal[start : start + len(click)] += amplitude * np.sin(2 * np.pi * 230 * click) * np.exp(-45 * click)
    if name == "44100-stereo":
        signal = np.column_stack((signal, -signal))
    wavfile.write(path, rate, np.rint(signal * 32767).astype(np.int16))
    return duration


def score(detected, expected):
    remaining = list(expected)
    errors = []
    for observed in detected:
        if remaining:
            nearest = min(remaining, key=lambda t: abs(t - observed))
            if abs(observed - nearest) <= TOLERANCE:
                errors.append(abs(observed - nearest) * 1000)
                remaining.remove(nearest)
    return dict(
        precision=len(errors) / len(detected) if detected else None,
        recall=len(errors) / len(expected) if len(expected) else None,
        max_error_ms=max(errors, default=None),
    )


def benchmark(folder):
    folder.mkdir(parents=True, exist_ok=True)
    rows = {}
    for name, times, bpm in fixtures():
        path = folder / (name + ".wav")
        length = author(path, name, times)
        start = time.perf_counter()
        sound = measure.audio(path, length * 30)
        decoded = time.perf_counter()
        result = measure.rhythm(sound, length)
        analyzed = time.perf_counter()
        spans = measure.activity(sound, length * 30)
        finished = time.perf_counter()
        rows[name] = dict(
            expected_seconds=list(times),
            expected_bpm=bpm,
            rhythm=result.model_dump(),
            deterministic=result == measure.rhythm(sound, length),
            pulse=score(result.beat_seconds, times),
            onsets=score([f / 30 for f in result.onset_frames], times),
            tempo_error=abs(result.tempo_bpm - bpm) if bpm and result.tempo_bpm else None,
            false_reliable=bpm is None and result.timing_origin == "detected",
            decode_ms=(decoded - start) * 1000,
            rhythm_ms=(analyzed - decoded) * 1000,
            activity_ms=(finished - analyzed) * 1000,
            activity=[s.model_dump() for s in spans],
        )
    for name in ("missing", "malformed"):
        path = folder / name
        if name == "malformed":
            path.write_bytes(b"invalid audio fixture")
        try:
            measure.audio(path, 30)
        except subprocess.CalledProcessError:
            rows[name] = {"decode": "rejected"}
        else:
            raise AssertionError(name)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    print(json.dumps(benchmark(parser.parse_args().folder), indent=2))
