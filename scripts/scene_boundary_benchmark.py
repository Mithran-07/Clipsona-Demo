"""Authored 30 fps scenes. All expected positions refer to the first frame after a cut."""

import argparse
import importlib.util
import json
import time
import tracemalloc
from pathlib import Path

import numpy as np

from cutback.v2.analysis.measure import measures


def cases():
    y, x = np.indices((48, 64))
    texture = ((x // 4 + y // 6) % 2 * 24 + 56).astype(np.uint8)
    a = np.repeat(texture[:, :, None], 3, axis=2)
    b = a + [120, 0, 100]

    def clip(*blocks):
        return np.concatenate([np.repeat(np.uint8(im)[None], n, axis=0) for n, im in blocks])

    yield "static", "hard", clip((30, a)), []
    yield "hard_cut", "hard", clip((12, a), (18, b)), [12]
    for label, width, offset in [("isolated_flash", 1, 150), ("multi_flash", 2, 110), ("temporary_exposure", 3, 52)]:
        yield label, "hard", clip((12, a), (width, a + offset), (15, a)), []
    yield "cp4a_flash", "hard", clip((12, a * 0 + 18), (1, a * 0 + 235), (17, a * 0 + 18)), []
    # A lighting cue on an uninterrupted take is labeled as continuity.
    yield "sustained_light", "lighting", clip((12, a), (18, a + 90)), []
    for name, width, n in [("rapid_alternation", 1, 12), ("six_frame", 6, 10), ("thirty_frame", 30, 4)]:
        yield name, "hard", clip(*[(width, b if i % 2 else a) for i in range(n)]), list(range(width, width * n, width))
    yield "fade", "gradual", np.uint8([a * (1 - t / 29) for t in range(30)]), []
    yield "dissolve", "gradual", np.uint8([a * (1 - t / 29) + b * t / 29 for t in range(30)]), []
    yield "pan", "motion", np.stack([np.roll(a, 2 * i, axis=1) for i in range(30)]), []
    bars = np.where(x % 6 < 3, 220, 10)
    zoom = [
        bars[
            np.clip(np.int32(24 + (y - 24) / (1 + i / 12)), 0, 47),
            np.clip(np.int32(32 + (x - 32) / (1 + i / 12)), 0, 63),
        ]
        for i in range(30)
    ]
    yield "zoom", "motion", np.repeat(np.uint8(zoom)[:, :, :, None], 3, axis=3), []
    yield "dark_cut", "low_signal", clip((12, a // 8), (18, b // 6)), [12]
    yield "low_contrast_cut", "low_signal", clip((12, a), (18, a + 16)), [12]
    yield "one_frame_clip", "hard", clip((1, a)), []
    yield "two_frames", "hard", clip((1, a), (1, b)), [1]
    yield "final_frame_cut", "hard", clip((29, a), (1, b)), [29]
    yield "one_frame_color_insert", "hard", clip((12, a), (1, b), (12, a)), [12, 13]
    yield "intentional_exposure_insert", "ambiguous", clip((12, a), (1, a + 150), (15, a)), [12, 13]


def evaluate(detector):
    rows = []
    for name, kind, frames, expected in cases():
        start = time.perf_counter()
        starts = detector(frames, 40)[0]
        elapsed = time.perf_counter() - start
        tracemalloc.start()
        repeat = detector(frames, 40)[0]
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        assert repeat == starts and starts[0] == 0 and starts == sorted(set(starts)) and starts[-1] < len(frames)
        actual = set(starts[1:])
        truth = set(expected)
        matched = actual & truth
        rows.append(
            dict(
                case=name,
                kind=kind,
                frames=len(frames),
                expected=expected,
                detected=starts[1:],
                tp=len(matched),
                fp=len(actual - truth),
                fn=len(truth - actual),
                precision=len(matched) / len(actual) if actual else None,
                recall=len(matched) / len(truth) if truth else None,
                timing_errors_frames=[0] * len(matched),
                elapsed_ms=1000 * elapsed,
                traced_peak_bytes=peak,
            )
        )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--baseline-module", type=Path, help="preserved CP4-A measure.py from the reviewed local commit"
    )
    options = parser.parse_args()
    detector = measures
    if options.baseline_module:
        spec = importlib.util.spec_from_file_location("cutback.v2.analysis.cp4a_measure", options.baseline_module)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        detector = module.measures
    print(json.dumps({"tolerance_frames": 0, "rows": evaluate(detector)}, indent=2))
