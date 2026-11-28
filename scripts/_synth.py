"""Tiny drum-loop synth used for placeholder music and sample reference audio."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf

SR = 44100


def drum_loop(bpm: float, seconds: float, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    out = np.zeros(n, dtype=np.float32)
    beat = 60.0 / bpm
    # kick: decaying pitch sweep on every beat
    kt = np.arange(int(0.25 * SR)) / SR
    kick = np.sin(2 * np.pi * (50 + 100 * np.exp(-kt * 30)) * kt) * np.exp(-kt * 9)
    # hat: short noise burst on the off-beat
    ht = np.arange(int(0.05 * SR)) / SR
    hat = rng.standard_normal(ht.size) * np.exp(-ht * 120) * 0.06
    # bass pad: simple chord tone that changes every bar
    notes = [55.0, 65.41, 49.0, 58.27]
    t = 0.0
    i = 0
    while t < seconds:
        s = int(t * SR)
        e = min(n, s + kick.size)
        out[s:e] += kick[: e - s] * 0.9
        hs = int((t + beat / 2) * SR)
        he = min(n, hs + hat.size)
        if hs < n:
            out[hs:he] += hat[: he - hs]
        if i % 4 == 0:
            bar = int(min(n - s, 4 * beat * SR))
            bt = np.arange(bar) / SR
            f = notes[(i // 4) % len(notes)]
            out[s:s + bar] += (np.sin(2 * np.pi * f * bt) * 0.12 * np.exp(-bt * 0.6)).astype(np.float32)
        t += beat
        i += 1
    peak = float(np.max(np.abs(out))) or 1.0
    return (out / peak * 0.8).astype(np.float32)


def write_wav(path: Path, audio: np.ndarray) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), audio, SR)
    return path
