"""Read the authored source-frame barcodes from the downloaded CP3-C fixture MP4."""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np


def frame_numbers(mp4, timeline):
    data = subprocess.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(mp4),
            "-an",
            "-vf",
            "crop=2:480:360:0",
            "-threads",
            "1",
            "-pix_fmt",
            "gray",
            "-f",
            "rawvideo",
            "pipe:1",
        ]
    )
    pixels = np.frombuffer(data, np.uint8).reshape(-1, 480, 2)
    decoded = np.zeros(len(pixels), dtype=int)
    for bit in range(8):
        y = round((2 * bit + 1) * 1280 / 48)
        decoded |= (pixels[:, y, 0] > 130).astype(int) << bit
    expected = [i for s in timeline["sequence"] for i in range(s["src_in"], s["src_out"])]
    np.testing.assert_array_equal(decoded, expected)
    return {
        "verified_frame_numbers": len(expected),
        "first_source_frame": expected[0],
        "last_source_frame": expected[-1],
    }


if __name__ == "__main__":
    print(json.dumps(frame_numbers(Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text()))))
