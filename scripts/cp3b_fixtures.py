"""Authored marker colors on exact frames for two 8-second originals."""

import subprocess

import numpy as np

from cp3a_fixtures import generate as references


def generate(folder):
    references(folder)
    for name, colors in [("tone", [(230, 10, 10), (230, 10, 230)]), ("quiet", [(10, 230, 10), (10, 230, 230)])]:
        rgb = np.array([colors[(f // 80) % 2] for f in range(240)], dtype=np.uint8)
        data = np.broadcast_to(rgb[:, None, None, :], (240, 48, 64, 3))
        args = [
            "ffmpeg",
            "-y",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            "64x48",
            "-framerate",
            "30",
            "-i",
            "pipe:0",
        ]
        if name == "tone":
            args += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=8", "-c:a", "aac"]
        subprocess.run(
            [*args, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(folder / (name + ".mp4"))],
            input=data.tobytes(),
            check=True,
        )
