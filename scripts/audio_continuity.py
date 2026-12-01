"""Inspect decoded stereo PCM at the saved edit boundaries. All amplitudes are sample measures."""

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np


def joins(samples, sequence):
    rows = []
    for left, right in zip(sequence, sequence[1:], strict=False):
        frame = right["start"]
        sample = frame * 1600
        before = samples[sample - 480 : sample]
        after = samples[sample : sample + 480]
        rows.append(
            dict(
                frame=frame,
                source_switch=left["asset_id"] != right["asset_id"],
                jump=float(np.max(abs(after[0] - before[-1]))),
                rms_before=float(np.sqrt(np.mean(before**2))),
                rms_after=float(np.sqrt(np.mean(after**2))),
            )
        )
    return rows


def inspect(path, timeline):
    raw = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-ac", "2", "-ar", "48000", "-f", "f32le", "-"]
    )
    samples = np.frombuffer(raw, "<f4").reshape(-1, 2)
    extent = timeline["sequence"][-1]["end"] * 1600
    if not extent <= len(samples) < extent + 1024:
        raise ValueError("decoded audio length outside the timeline and final AAC block")
    presented = samples[:extent]
    return dict(
        samples_per_channel=extent,
        decoder_padding=len(samples) - extent,
        sample_peak=float(np.max(abs(presented))),
        channel_samples_at_full_scale=int(np.sum(abs(presented) >= 1)),
        joins=joins(presented, timeline["sequence"]),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mp4", type=Path)
    parser.add_argument("timeline", type=Path)
    args = parser.parse_args()
    print(json.dumps(inspect(args.mp4, json.loads(args.timeline.read_text())), indent=2))
