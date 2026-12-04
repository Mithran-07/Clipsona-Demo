"""Bounded, local MP4/WAV processing. Only editor-generated arguments reach FFmpeg."""

import json
import math
import os
import selectors
import signal
import subprocess
import time
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from ..projects import Problem

MIB = 1024**2
INPUT = ["-protocol_whitelist", "file", "-format_whitelist", "mov,wav", "-max_pixels", "2073600", "-threads", "2"]


@dataclass(frozen=True)
class Limits:
    file_bytes: int = 200 * MIB
    job_bytes: int = 500 * MIB
    job_seconds: int = 180
    manual_seconds: int = 300
    project_bytes: int = 2 * 1024 * MIB
    workspace_bytes: int = 8 * 1024 * MIB
    max_assets: int = 64
    master_bytes: int = 160 * MIB
    preview_bytes: int = 32 * MIB
    disk_reserve: int = 64 * MIB
    probe_timeout: float = 45
    encode_timeout: float = 180


def run(args: list[str], directory: Path, timeout: float, max_output: int = 8 * MIB) -> bytes:
    """Drain bounded output; never return private decoder diagnostics to clients."""
    deadline = time.monotonic() + timeout
    with subprocess.Popen(
        args,
        cwd=directory,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    ) as child:
        output = bytearray()
        try:
            with selectors.DefaultSelector() as poll:
                poll.register(child.stdout, selectors.EVENT_READ)
                poll.register(child.stderr, selectors.EVENT_READ)
                while poll.get_map():
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise Problem(422, "MEDIA_TIMEOUT")
                    for key, _ in poll.select(remaining):
                        chunk = os.read(key.fd, 65536)
                        if not chunk:
                            poll.unregister(key.fileobj)
                        elif key.fileobj is child.stderr:
                            raise Problem(422, "MEDIA_DECODE_FAILED")
                        else:
                            output.extend(chunk)
                            if len(output) > max_output:
                                raise Problem(413, "MEDIA_ANALYSIS_LIMIT")
            if child.wait(timeout=max(0, deadline - time.monotonic())):
                raise Problem(422, "MEDIA_DECODE_FAILED")
            return bytes(output)
        except subprocess.TimeoutExpired as e:
            raise Problem(422, "MEDIA_TIMEOUT") from e
        finally:
            if child.poll() is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError) as signal_error:
                    # macOS can report EPERM while the group leader exits but is not yet waitable.
                    try:
                        child.wait(timeout=0.1)
                    except subprocess.TimeoutExpired:
                        raise signal_error from None
                else:
                    child.wait()


def probe(directory, name, flags, limits):
    args = ["ffprobe", "-v", "error", "-max_alloc", "268435456", *INPUT, *flags, "-of", "json", name]
    return json.loads(run(args, directory, limits.probe_timeout))


def info(directory: Path, name: str, limits: Limits) -> dict:
    data = probe(directory, name, ["-show_streams", "-show_format"], limits)
    streams = data["streams"]
    video = [s for s in streams if s["codec_type"] == "video"]
    audio = [s for s in streams if s["codec_type"] == "audio"]
    if len(video) + len(audio) != len(streams) or len(video) > 1 or len(audio) > 1 or not streams:
        raise Problem(415, "UNSUPPORTED_STREAM_LAYOUT")
    fmt = data["format"]
    # Some MP4s have a nonzero origin. Apply duration limits to track spans.
    for s in streams:
        if not 0 < Fraction(s["duration"]) <= limits.manual_seconds + Fraction(1, 30):
            raise Problem(413, "MEDIA_DURATION_LIMIT")
    if video:
        v = video[0]
        sar = (
            Fraction(v.get("sample_aspect_ratio", "1:1").replace(":", "/"))
            if v.get("sample_aspect_ratio") not in (None, "N/A")
            else Fraction(1)
        )
        w, h = v["width"], v["height"]
        if (
            not 0 < w * h <= 2073600
            or max(w, h) > 2048
            or min(w, h) < 2
            or not Fraction(1, 4) <= sar <= 4
            or v.get("field_order") not in (None, "unknown", "progressive")
            or v["codec_name"] != "h264"
            or v["pix_fmt"] not in ("yuv420p", "yuvj420p")
            or v.get("color_transfer") not in (None, "unknown", "bt709", "smpte170m", "bt470bg")
            or v.get("disposition", {}).get("attached_pic", 0)
        ):
            raise Problem(415, "UNSUPPORTED_VIDEO")
        fps = Fraction(v["avg_frame_rate"])
        if not 0 < fps <= 120 or fps * Fraction(v["duration"]) * w * h > 3_000_000_000:
            raise Problem(413, "DECODE_WORK_LIMIT")
        matrix = next((d for d in v.get("side_data_list", []) if d.get("side_data_type") == "Display Matrix"), {})
        rotation = matrix.get("rotation", 0)
        if rotation not in (0, 90, -90, 180, -180, 270, -270):
            raise Problem(415, "UNSUPPORTED_ROTATION")
        if matrix:
            rows = [
                list(map(int, line.split(":")[1].split()))
                for line in matrix["displaymatrix"].splitlines()
                if ":" in line
            ]
            a, b, _ = rows[0]
            c, d, _ = rows[1]
            if a * d - b * c != 65536**2 or any(x not in (0, 65536, -65536) for x in (a, b, c, d)):
                raise Problem(415, "UNSUPPORTED_DISPLAY_MATRIX")
        video = {
            k: v.get(k)
            for k in (
                "codec_name",
                "width",
                "height",
                "pix_fmt",
                "color_transfer",
                "time_base",
                "start_pts",
                "duration",
                "avg_frame_rate",
                "r_frame_rate",
            )
        }
        video.update(rotation=rotation, sar=str(sar))
    if audio:
        a = audio[0]
        if (
            a["codec_name"] not in ("aac", "pcm_s16le", "pcm_s24le", "pcm_s32le")
            or a["channels"] not in (1, 2)
            or not 8000 <= int(a["sample_rate"]) <= 96000
        ):
            raise Problem(415, "UNSUPPORTED_AUDIO")
        audio = {k: a.get(k) for k in ("codec_name", "channels", "sample_rate", "start_pts", "duration", "time_base")}
    return {
        "container": fmt["format_name"],
        "major_brand": fmt.get("tags", {}).get("major_brand"),
        "duration": fmt["duration"],
        "video": video or None,
        "audio": audio or None,
    }


def frames(directory, name, stream, limits):
    data = probe(
        directory,
        name,
        [
            "-select_streams",
            stream,
            "-show_frames",
            "-show_entries",
            "frame=pts,duration,width,height,nb_samples:frame_side_data=",
        ],
        limits,
    )
    rows = data.get("frames", [])
    if not rows or any("pts" not in r for r in rows):
        raise Problem(422, "MISSING_DECODED_PTS")
    pts = [r["pts"] for r in rows]
    if any(b <= a for a, b in zip(pts, pts[1:], strict=False)):
        raise Problem(422, "NON_MONOTONIC_PTS")
    return rows


def decode(directory, name, limits, expected_kind=None):
    media = info(directory, name, limits)
    if expected_kind and expected_kind != ("video" if media["video"] else "music"):
        raise Problem(415, "MEDIA_KIND_MISMATCH")
    for kind in ("video", "audio"):
        track = media[kind]
        if not track:
            continue
        rows = frames(directory, name, kind[0], limits)
        tb = Fraction(track["time_base"])
        if tb <= 0:
            raise Problem(422, "INVALID_TIME_BASE")
        pts = [r["pts"] for r in rows]
        if kind == "video":
            if any((r["width"], r["height"]) != (track["width"], track["height"]) for r in rows):
                raise Problem(415, "CHANGING_DIMENSIONS")
            tail = rows[-1].get("duration", 0) * tb
            if tail <= 0:
                raise Problem(422, "UNKNOWN_LAST_FRAME_DURATION")
            if len(rows) * track["width"] * track["height"] > 3_000_000_000:
                raise Problem(413, "DECODE_WORK_LIMIT")
            track.update(
                pts=pts,
                frame_count=len(pts),
                variable_intervals=len(set(b - a for a, b in zip(pts, pts[1:], strict=False))) > 1,
            )
        else:
            samples = sum(r["nb_samples"] for r in rows)
            track["decoded_samples"] = samples
            tail = Fraction(rows[-1]["nb_samples"], int(track["sample_rate"]))
        span = (pts[-1] - pts[0]) * tb + tail
        if not 0 < span <= limits.manual_seconds + Fraction(1, 20):
            raise Problem(413, "MEDIA_DURATION_LIMIT")
        track.update(first_pts=pts[0], span=str(span))
        if Fraction(track["duration"]) - span > max(Fraction(1, 20), tail):
            raise Problem(422, "INCONSISTENT_DECODED_DURATION")
    if media["video"] and media["audio"]:
        origins = [Fraction(t["time_base"]) * t["first_pts"] for t in (media["video"], media["audio"])]
        if abs(origins[0] - origins[1]) > limits.manual_seconds:
            raise Problem(413, "MEDIA_OFFSET_LIMIT")
    return media


def dimensions(video, edge):
    w = Fraction(video["width"]) * Fraction(video["sar"])
    h = Fraction(video["height"])
    if video["rotation"] % 180:
        w, h = h, w
    scale = min(Fraction(1), Fraction(edge) / max(w, h))
    return tuple(max(2, 2 * round(v * scale / 2)) for v in (w, h))


def check_video(track, count):
    tb = Fraction(track["time_base"])
    if (
        track["frame_count"] != count
        or track["sar"] != "1"
        or track["rotation"] % 360
        or any(pts * tb != Fraction(i, 30) for i, pts in enumerate(track["pts"]))
    ):
        raise Problem(422, "CONFORM_TIMING_MISMATCH")


def ticks(span):
    return math.ceil(Fraction(span) * 30)
