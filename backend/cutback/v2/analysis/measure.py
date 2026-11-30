"""Deterministic image and signal observations on bounded conform masters."""

import subprocess

import numpy as np
from scipy.signal import find_peaks

from ...media import probe
from ..projects import Problem
from .contracts import Interval, Pacing, Rhythm, Visual

WIDTH, HEIGHT = 64, 48
RATE = 12000
HOP = 120


def decode(path, args):
    return subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-threads",
            "1",
            "-filter_threads",
            "1",
            "-i",
            str(path),
            *args,
            "pipe:1",
        ],
        capture_output=True,
        check=True,
        timeout=30,
    ).stdout


def images(path, ref):
    info = probe(path)
    if (info.width, info.height, info.has_audio) != (ref.width, ref.height, ref.has_audio):
        raise Problem(409, "ANALYSIS_MASTER_MISMATCH")
    raw = decode(
        path,
        [
            "-an",
            "-vf",
            f"scale={WIDTH}:{HEIGHT}:flags=area",
            "-fps_mode",
            "passthrough",
            "-frames:v",
            str(ref.frame_count + 1),
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
        ],
    )
    if len(raw) != ref.frame_count * HEIGHT * WIDTH * 3:
        raise Problem(409, "ANALYSIS_FRAME_COUNT")
    return np.frombuffer(raw, np.uint8).reshape(-1, HEIGHT, WIDTH, 3)


def audio(path, frames):
    raw = decode(path, ["-vn", "-t", str((frames + 1) / 30), "-ac", "2", "-ar", str(RATE), "-f", "f32le"])
    return np.frombuffer(raw, "<f4").reshape(-1, 2)


def measures(rgb, threshold):
    # Per-frame features keep peak working memory independent of feature count.
    brightness, sharpness, delta = [], [], []
    previous = None
    for image in rgb:
        image = image.astype(np.float32)
        y = 0.299 * image[:, :, 0] + 0.587 * image[:, :, 1] + 0.114 * image[:, :, 2]
        lap = y[1:-1, :-2] + y[1:-1, 2:] + y[:-2, 1:-1] + y[2:, 1:-1] - 4 * y[1:-1, 1:-1]
        brightness.append(y.mean())
        sharpness.append(lap.var())
        delta.append(float(np.abs(image - previous).mean()) if previous is not None else 0.0)
        previous = image
    shifts = np.array(delta)
    bounds = [0, *map(int, np.flatnonzero(shifts >= threshold))]
    if len(bounds) > 240:
        raise Problem(413, "ANALYSIS_SHOT_LIMIT")

    def visual(start, end):
        luma = brightness[start:end]
        return Visual(
            motion_mad=float(shifts[start + 1 : end].mean()) if end > start + 1 else 0.0,
            sharpness_laplacian_variance=float(np.mean(sharpness[start:end])),
            brightness_mean=float(np.mean(luma)),
            brightness_p10=float(np.percentile(luma, 10)),
            brightness_p90=float(np.percentile(luma, 90)),
        )

    return bounds, visual


def pacing(lengths, nrefs=1):
    return Pacing(
        durations=lengths,
        shot_count=len(lengths),
        mean_frames=float(np.mean(lengths)),
        median_frames=float(np.median(lengths)),
        std_frames=float(np.std(lengths)),
        cuts_per_10s=(len(lengths) - nrefs) * 300 / sum(lengths),
    )


def activity(sound, count):
    samples = RATE // 30
    padded = np.zeros((count * samples, 2), np.float32)
    n = min(len(padded), len(sound))
    padded[:n] = sound[:n]
    rms = np.sqrt(np.mean(padded.reshape(count, samples, 2) ** 2, axis=(1, 2)))
    edges = np.diff(np.r_[False, rms >= 0.01, False].astype(int))
    return [
        Interval(src_in=int(a), src_out=int(b))
        for a, b in zip(np.where(edges == 1)[0], np.where(edges == -1)[0], strict=True)
    ]


def rhythm(sound, duration):
    # Measured envelope peaks can support a pulse estimate. Retain their original positions.
    n = len(sound) // HOP
    power = np.mean(sound**2, axis=1)
    envelope = np.sqrt(power[: n * HOP].reshape(n, HOP).mean(axis=1)) if n else np.array([])
    flux = np.maximum(0, np.diff(envelope, prepend=0)) if n else np.array([])
    strength = float(flux.max(initial=0))
    peaks, _ = find_peaks(np.r_[0, flux, 0], height=max(0.012, 0.18 * strength), distance=12)
    peaks = peaks - 1
    # librosa time conversion on the observed onset samples, with no grid fitting.
    if len(peaks):
        from librosa import samples_to_time

        times = samples_to_time(peaks * HOP, sr=RATE)
    else:
        times = np.array([])
    gaps = np.diff(times)
    steady = (
        len(times) >= 4
        and duration >= 2
        and 0.25 <= np.median(gaps) <= 1.5
        and np.max(np.abs(gaps - np.median(gaps))) <= 0.18 * np.median(gaps)
    )
    detected = times.tolist() if steady else []

    def project_frame(t):
        return min(int(t * 30 + 0.5), max(0, int(np.ceil(duration * 30)) - 1))

    return Rhythm(
        duration_seconds=duration,
        rms=float(np.sqrt(power.mean())) if len(power) else 0.0,
        peak_onset_strength=strength,
        onset_frames=[project_frame(t) for t in times],
        beat_seconds=detected,
        beat_frames=[project_frame(t) for t in detected],
        tempo_bpm=60 / float(np.median(gaps)) if steady else None,
        timing_origin="detected" if steady else "unknown",
        warnings=[] if steady else ["Insufficient evidence of a steady pulse"],
    )
