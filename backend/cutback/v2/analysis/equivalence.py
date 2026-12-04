"""Project-local evidence from full native decoded original pictures and audio."""

import hashlib
import re
from fractions import Fraction

from .. import store
from ..assets.probe import INPUT, run
from ..projects import Problem
from .contracts import MAX_FRAMES

METHOD = "original-framehash/1"
COLOR = "color_range,color_space,color_transfer,color_primaries,chroma_location,field_order"
HASH = re.compile(r"[a-f0-9]{64}")


def frame_identity(path, original):
    """Return None on incomplete/unsupported evidence. Callers verify the registered bytes first."""
    video, audio = original["video"], original["audio"]
    if not 0 < video["frame_count"] <= MAX_FRAMES:
        return None
    clock = Fraction(video["time_base"])
    base = video["first_pts"] * clock
    try:
        color = run(
            [
                "ffprobe",
                "-v",
                "error",
                *INPUT,
                "-select_streams",
                "v:0",
                "-show_entries",
                f"stream={COLOR}",
                "-of",
                "default=noprint_wrappers=1",
                path.name,
            ],
            path.parent,
            5,
            4096,
        ).decode()
        data = run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-max_alloc",
                "268435456",
                *INPUT,
                "-copyts",
                "-noautorotate",
                "-i",
                path.name,
                "-map",
                "0:v:0",
                "-map",
                "0:a:0?",
                "-fps_mode:v",
                "passthrough",
                "-enc_time_base:v",
                "demux",
                "-c:v",
                "rawvideo",
                "-pix_fmt",
                video["pix_fmt"],
                "-threads:v",
                "1",
                "-c:a",
                "pcm_f32le",
                "-f",
                "framehash",
                "-hash",
                "SHA256",
                "pipe:1",
            ],
            path.parent,
            30,
            2 * 1024 * 1024,
        )
        shape = [video[k] for k in ("width", "height", "pix_fmt", "sar", "rotation", "span")]
        picture = hashlib.sha256(store.canonical([METHOD, shape, color]).encode())
        sound = (
            hashlib.sha256(store.canonical([METHOD, audio["channels"], audio["sample_rate"]]).encode())
            if audio
            else None
        )
        clocks = {}
        count = samples = 0
        for line in data.decode("ascii").splitlines():
            if line.startswith("#tb "):
                key, value = line[4:].split(":")
                clocks[int(key)] = Fraction(value.strip())
            elif line and not line.startswith("#"):
                stream, _, pts, duration, size, checksum = (v.strip() for v in line.split(","))
                index = int(stream)
                if not HASH.fullmatch(checksum) or int(size) <= 0 or int(duration) <= 0:
                    return None
                moment = int(pts) * clocks[index]
                if index == 0:
                    if count >= video["frame_count"] or moment != video["pts"][count] * clock:
                        return None
                    target = picture
                    count += 1
                elif index == 1 and sound is not None:
                    target = sound
                    samples += int(size) // (4 * audio["channels"])
                else:
                    return None
                target.update(f"{moment - base},{int(duration) * clocks[index]},{size},{checksum}\n".encode())
        if count != video["frame_count"] or (audio and samples != audio["decoded_samples"]):
            return None
        return {"picture": picture.hexdigest(), "audio": sound.hexdigest() if sound else "absent"}
    except (OSError, ValueError, KeyError, Problem):
        return None


def identities(bundle):
    return {
        e.asset_id: e.values
        for e in bundle.evidence
        if e.observation == "decoded_identity" and e.origin == "measured" and e.configuration.get("method") == METHOD
    }
