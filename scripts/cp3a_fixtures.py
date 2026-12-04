"""Two seconds of alternating synthetic cards, with cuts authored on the 30 fps clock."""

import subprocess
import wave
from pathlib import Path

import numpy as np


def generate(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    for name, step in [("rapid", 6), ("slow", 30)]:
        values = np.where(np.arange(60) // step % 2, 235, 18).astype(np.uint8)
        rgb = np.broadcast_to(values[:, None, None, None], (60, 48, 64, 3))
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-y",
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
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                str(folder / (name + ".mp4")),
            ],
            input=rgb.tobytes(),
            check=True,
        )
    rate = 48000
    samples = np.zeros(4 * rate, dtype="<i2")
    for pos in np.arange(0.25, 4, 0.5):
        t = np.arange(rate // 20) / rate
        samples[int(pos * rate) : int(pos * rate) + len(t)] = (
            15000 * np.sin(2 * np.pi * 240 * t) * np.exp(-t * 35)
        ).astype("<i2")
    with wave.open(str(folder / "pulse.wav"), "wb") as f:
        f.setparams((1, 2, rate, 0, "NONE", "uncompressed"))
        f.writeframes(samples.tobytes())
    # Alternate cards at four authored pulse times and retain PCM with the source.
    values = np.where(np.searchsorted([8, 23, 38, 53], np.arange(60), side="right") % 2, 235, 18).astype(np.uint8)
    rgb = np.broadcast_to(values[:, None, None, None], (60, 48, 64, 3))
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-y",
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
            "-i",
            str(folder / "pulse.wav"),
            "-t",
            "2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "pcm_s16le",
            str(folder / "aligned.mov"),
        ],
        input=rgb.tobytes(),
        check=True,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-i",
            str(folder / "slow.mp4"),
            "-frames:v",
            "1",
            "-c:v",
            "libx264",
            str(folder / "one.mp4"),
        ],
        check=True,
    )


def examples(directory):
    """Create a private disposable registry and export public-shape synthetic examples."""
    import json
    import time

    from cp1b_fixtures import generate as source_media
    from cutback.v2 import projects, store
    from cutback.v2.analysis.contracts import AnalysisBundle, Selection
    from cutback.v2.analysis.pipeline import analyze, fingerprint, inventory
    from cutback.v2.assets.service import MediaService, Scope

    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    folder = directory / "inputs"
    source_media(folder)
    generate(folder)
    database = directory / "registry.sqlite"
    store.initialize(database)
    service = MediaService(database)
    with store.transaction(database, write=True) as db:
        scope = Scope("local", "w_demo", projects.create(db, "w_demo", "CP3-A examples", "local")["id"])
    assets = {}
    for file in ["rapid.mp4", "slow.mp4", "aligned.mov", "a.mp4", "short.mp4", "pulse.wav"]:
        with (folder / file).open("rb") as f:
            assets[file] = service.ingest(
                scope, f, file, "music" if file.endswith(".wav") else "video", rights_confirmed=True
            ).id
    for name, refs in [
        ("rapid", ["rapid.mp4"]),
        ("slow", ["slow.mp4"]),
        ("combined", ["rapid.mp4", "slow.mp4", "aligned.mov"]),
    ]:
        selection = Selection(
            references=[assets[n] for n in refs],
            sources=[assets["a.mp4"], assets["short.mp4"]],
            music=assets["pulse.wav"],
            rights_confirmed=True,
            speech_provider="fixture",
            semantic_provider="fixture",
        )
        start = time.monotonic()
        cache_key = fingerprint(scope, selection, inventory(service, scope, selection))
        bundle = analyze(database, scope, selection, cache_key, lambda stage: None)
        AnalysisBundle.model_validate_json(bundle.model_dump_json())
        (directory / (name + ".json")).write_text(bundle.model_dump_json(indent=2) + "\n")
        print(
            json.dumps(
                {
                    "name": name,
                    "seconds": round(time.monotonic() - start, 3),
                    "id": bundle.bundle_id,
                    "median": bundle.profile.pacing.median_frames,
                }
            )
        )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_directory", type=Path)
    examples(parser.parse_args().new_directory)
