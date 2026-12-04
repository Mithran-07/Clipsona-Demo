"""Generate and register a new, private synthetic CP1-B fixture workspace."""

import argparse
import json
import subprocess
import time
from pathlib import Path

from cutback.v2 import projects, store
from cutback.v2.assets.service import MediaService, Scope


def generate(directory: Path) -> dict[str, Path]:
    directory.mkdir(mode=0o700)

    def ff(name, *args):
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-n", "-filter_threads", "1", *args, str(directory / name)],
            check=True,
        )

    video = ["-f", "lavfi", "-i", "color=red:s=96x64:r=30:d=0.4"]
    tone = ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=0.4"]
    ff(
        "a.mp4",
        *video,
        *tone,
        "-vf",
        "drawbox=color=blue:t=fill:enable='gte(n,6)',drawbox=x=0:y=0:w=24:h=16:color=white:t=fill",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
    )
    ff("b.mp4", "-f", "lavfi", "-i", "color=lime:s=960x540:r=30:d=0.4", "-c:v", "libx264")
    ff("short.mp4", "-i", str(directory / "b.mp4"), "-frames:v", "6", "-c:v", "libx264")
    ff("rotate.mp4", "-display_rotation:v:0", "90", "-i", str(directory / "a.mp4"), "-map", "0", "-c", "copy")
    ff(
        "vfr.mp4",
        *video,
        "-vf",
        "select='eq(n,0)+eq(n,1)+eq(n,3)+eq(n,4)+eq(n,9)+eq(n,11)'",
        "-fps_mode",
        "vfr",
        "-c:v",
        "libx264",
    )
    ff(
        "offset.mov",
        *video,
        "-itsoffset",
        "0.2",
        *tone,
        "-map",
        "0:v",
        "-map",
        "1:a",
        "-c:v",
        "libx264",
        "-c:a",
        "pcm_s16le",
        "-output_ts_offset",
        "2",
    )
    ff("fast.mp4", "-f", "lavfi", "-i", "testsrc2=s=64x48:r=60:d=0.4", "-vf", "setsar=2", "-c:v", "libx264")
    ff("music.wav", "-f", "lavfi", "-i", "sine=frequency=880:sample_rate=44100:duration=0.5", "-c:a", "pcm_s16le")
    (directory / "bad.mp4").write_bytes(b"synthetic non-media")
    return {p.stem: p for p in sorted(directory.iterdir())}


def setup(directory: Path):
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    sources = generate(directory / "inputs")
    dbpath = directory / "registry.sqlite"
    store.initialize(dbpath)
    with store.transaction(dbpath, write=True) as db:
        project = projects.create(db, "w_demo", "Synthetic media", "local")["id"]
    scope = Scope("local", "w_demo", project)
    service = MediaService(dbpath)
    records = {}
    for name, path in sources.items():
        if name == "bad":
            continue
        start = time.monotonic()
        with path.open("rb") as file:
            ref = service.ingest(
                scope,
                file,
                "take.mp4" if name in ("a", "b") else path.name,
                "music" if name == "music" else "video",
                rights_confirmed=True,
            )
        records[name] = {
            "ref": ref.model_dump(),
            "input_bytes": path.stat().st_size,
            "seconds": round(time.monotonic() - start, 3),
        }
    result = {"project_id": project, "workspace_id": scope.workspace, "assets": records}
    (directory / "registered.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_directory", type=Path)
    options = parser.parse_args()
    print(json.dumps(setup(options.new_directory), indent=2))
