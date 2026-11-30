"""Compile and execute an immutable, private TimelineV1 export snapshot."""

import hashlib
import json
import math
import os
import shutil
import subprocess
import time
from collections.abc import Callable
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal

from PIL import Image, ImageDraw, ImageFont, features
from PIL import __version__ as pillow_version
from pydantic import BaseModel, ConfigDict, Field

from . import projects, store
from .assets.probe import INPUT, MIB
from .assets.service import MediaService, Scope, authorize
from .projects import Problem
from .timeline import MediaRef, TimelineV1

VERSION = "timeline-h264/1"
FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
RASTERIZER = f"Pillow {pillow_version}, FreeType {features.version('freetype2')}, BASIC layout"
SAMPLE_RATE = 48_000
SAMPLES_PER_FRAME = 1_600
PIXEL_BYTES = 720 * 1280 * 3 // 2
SAMPLE_BYTES = 8  # Two float32 channels.
OUTPUT_CAP = 80 * MIB
DISK_RESERVE = 96 * MIB
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Master(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    ref: MediaRef
    path: Path
    bytes: int
    sha256: Digest
    original_sha256: Digest
    derivative_identity: Digest
    transform: str
    ffmpeg: str
    sample_count: int | None


class CaptionFont(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Literal["demo-bold"] = "demo-bold"
    path: Path
    sha256: Digest
    rasterizer: str


class RenderManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    job_id: str
    timeline: TimelineV1
    timeline_digest: Digest
    frame_count: Annotated[int, Field(ge=1, le=900)]
    masters: dict[str, Master]
    font: CaptionFont
    renderer: str = VERSION
    ffmpeg: str

    @property
    def snapshot_digest(self) -> str:
        # Paths are private and can change independently from media identity.
        identity = self.model_dump(mode="json", exclude={"job_id", "timeline"})
        identity["font"].pop("path")
        for entry in identity["masters"].values():
            entry.pop("path")
        return store.digest(store.canonical(identity))


def _hash(path: Path) -> str:
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


@lru_cache(maxsize=1)
def _ffmpeg() -> str:
    try:
        result = subprocess.run(
            ["ffmpeg", "-version"], stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=5
        )
        return result.stdout.decode().splitlines()[0]
    except (OSError, subprocess.SubprocessError, IndexError, UnicodeError):
        raise Problem(503, "RENDER_ENCODER_UNAVAILABLE") from None


def compile_manifest(media: MediaService, scope: Scope, revision: int, job_id: str) -> RenderManifest:
    """Read the target revision by ID and resolve only authorized, registered masters."""
    with store.transaction(media.database) as db:
        authorize(db, scope)
        timeline = projects.version(db, scope.workspace, scope.project, revision)
        try:
            timeline.require_renderable()
        except ValueError:
            raise Problem(422, "EMPTY_TIMELINE") from None
        projects.verify_assets(db, timeline)
    used = {s.asset_id for s in timeline.sequence}
    if timeline.music:
        used.add(timeline.music.asset_id)
    masters = {}
    for ref in timeline.assets:
        if ref.id not in used:
            continue
        try:
            manifest = media.metadata(scope, ref.id)
            normalized = manifest["normalized"]
            path = media.resolve(scope, ref.id, "normalized")
            track = normalized["video"] if ref.kind == "video" else normalized["audio"]
            valid_track = (
                track["frame_count"] == ref.frame_count
                and (track["width"], track["height"]) == (ref.width, ref.height)
                and bool(normalized["audio"]) == ref.has_audio
                if ref.kind == "video"
                else track["codec_name"] == "pcm_s16le"
            )
            if (
                (manifest["asset_id"], manifest["workspace_id"], manifest["project_id"])
                != (ref.id, scope.workspace, scope.project)
                or normalized["bytes"] != path.size
                or path.path.is_symlink()
                or not valid_track
            ):
                raise Problem(409, "RENDER_MEDIA_CHANGED", asset_id=ref.id)
            samples = track["decoded_samples"] if ref.kind == "music" else None
            if samples is not None and not (ref.frame_count - 1) * SAMPLES_PER_FRAME < samples <= (
                ref.frame_count * SAMPLES_PER_FRAME
            ):
                raise Problem(409, "RENDER_MEDIA_CHANGED", asset_id=ref.id)
            masters[ref.id] = Master(
                ref=ref,
                path=path.path,
                bytes=path.size,
                sha256=normalized["sha256"],
                original_sha256=manifest["original_sha256"],
                derivative_identity=manifest["derivative_identity"],
                transform=manifest["transform"],
                ffmpeg=manifest["ffmpeg"],
                sample_count=samples,
            )
        except (OSError, KeyError, TypeError, ValueError):
            raise Problem(409, "RENDER_MEDIA_CHANGED", asset_id=ref.id) from None
    try:
        font_path = Path(os.environ.get("CUTBACK_V2_CAPTION_FONT", str(FONT))).expanduser().resolve()
        font = CaptionFont(
            path=font_path,
            sha256=_hash(font_path),
            rasterizer=RASTERIZER,
        )
    except OSError:
        raise Problem(503, "RENDER_FONT_UNAVAILABLE") from None
    return RenderManifest(
        job_id=job_id,
        timeline=timeline,
        timeline_digest=store.digest(store.canonical(timeline.model_dump(mode="json"))),
        frame_count=timeline.sequence[-1].end,
        masters=masters,
        font=font,
        ffmpeg=_ffmpeg(),
    )


def _runner(directory: Path, timeout: float) -> Callable:
    deadline = time.monotonic() + timeout

    def run(args: list[str], stdout=subprocess.DEVNULL) -> bytes:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise Problem(503, "RENDER_TIMEOUT")
        # Join the worker's process group so terminating a job also stops its FFmpeg children.
        try:
            result = subprocess.run(
                args,
                cwd=directory,
                stdin=subprocess.DEVNULL,
                stdout=stdout,
                stderr=subprocess.PIPE,
                check=True,
                timeout=remaining,
            )
        except subprocess.TimeoutExpired:
            raise Problem(503, "RENDER_TIMEOUT") from None
        except (OSError, subprocess.CalledProcessError):
            raise Problem(422, "RENDER_ENCODER_FAILED") from None
        if result.stderr:
            raise Problem(422, "RENDER_ENCODER_FAILED")
        return result.stdout

    return run


FFMPEG = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-filter_threads", "2", "-filter_complex_threads", "2"]


def _span(run, args, stream, expected):
    start = stream.tell()
    run(args, stdout=stream)
    if stream.tell() - start != expected:
        raise Problem(422, "RENDER_SPAN_MISMATCH")


def _audio(run, master, file, first, frames, gain):
    target_samples = frames * SAMPLES_PER_FRAME
    if not gain or not master.ref.has_audio:
        file.write(b"\x00" * (target_samples * SAMPLE_BYTES))
        return
    low = first * SAMPLES_PER_FRAME
    high = low + target_samples
    _span(
        run,
        [
            *FFMPEG,
            *INPUT,
            "-i",
            str(master.path),
            "-map",
            "0:a:0",
            "-af",
            f"atrim=start_sample={low}:end_sample={high},asetpts=N/SR/TB,"
            f"apad=whole_len={target_samples},volume={gain / 1000},aformat=sample_fmts=flt:channel_layouts=stereo",
            "-f",
            "f32le",
            "pipe:1",
        ],
        file,
        target_samples * SAMPLE_BYTES,
    )


def _cover(ref):
    # Crop to the nearest even source-sized cover window first, so extreme
    # aspect ratios cannot produce enormous intermediate scaled frames.
    w, h = ref.width, ref.height
    width = min(w, 2 * math.ceil(Fraction(h * 9, 32)))
    height = min(h, 2 * math.ceil(Fraction(w * 16, 18)))
    return (
        f"crop={width}:{height},"
        "scale=720:1280:force_original_aspect_ratio=increase:force_divisible_by=2,"
        "crop=720:1280,setsar=1,format=yuv420p"
    )


def _render_tracks(manifest, work, run):
    with (work / "video.yuv").open("xb", buffering=0) as video, (work / "linked.f32").open("xb", buffering=0) as audio:
        for segment in manifest.timeline.sequence:
            frames = segment.end - segment.start
            master = manifest.masters[segment.asset_id]
            _span(
                run,
                [
                    *FFMPEG,
                    *INPUT,
                    "-i",
                    str(master.path),
                    "-map",
                    "0:v:0",
                    "-vf",
                    f"trim=start_frame={segment.src_in}:end_frame={segment.src_out},setpts=PTS-STARTPTS,"
                    + _cover(master.ref),
                    "-fps_mode",
                    "passthrough",
                    "-threads:v",
                    "2",
                    "-f",
                    "rawvideo",
                    "pipe:1",
                ],
                video,
                frames * PIXEL_BYTES,
            )
            _audio(run, master, audio, segment.src_in, frames, 0 if segment.audio.mute else segment.audio.gain_milli)
    music = manifest.timeline.music
    if music and not music.mute and music.gain_milli:
        master = manifest.masters[music.asset_id]
        # The last decoded PCM block can cover only part of a project frame.
        if music.src_in * SAMPLES_PER_FRAME < master.sample_count:
            with (work / "music.f32").open("xb", buffering=0) as bed:
                _audio(run, master, bed, music.src_in, manifest.frame_count, music.gain_milli)


def _lines(text, draw, font, width):
    lines = []
    for paragraph in text.splitlines():
        current = ""
        for word in paragraph.expandtabs(4).split(" "):
            joined = current + (" " if current else "") + word
            if current and draw.textlength(joined, font=font) > width:
                lines.append(current)
                current = ""
            while draw.textlength(word, font=font) > width:
                split = next(i for i in range(len(word) - 1, 0, -1) if draw.textlength(word[:i], font=font) <= width)
                lines.append(word[:split])
                word = word[split:]
            current = current + (" " if current else "") + word
        lines.append(current)
    return "\n".join(lines)


def _caption_images(manifest, work):
    if not manifest.timeline.captions:
        return False
    transparent = Image.new("RGBA", (720, 1280))
    blank = work / "transparent.png"
    transparent.save(blank)
    selected = [blank] * manifest.frame_count
    for index, cue in enumerate(manifest.timeline.captions):
        image = transparent.copy()
        draw = ImageDraw.Draw(image)
        # BASIC is pinned for deterministic Latin glyph layout. Tamil shaping is outside this renderer.
        font = ImageFont.truetype(str(manifest.font.path), cue.size_px, layout_engine=ImageFont.Layout.BASIC)
        text = _lines(cue.text, draw, font, 644)
        bounds = draw.multiline_textbbox((0, 0), text, font=font, align="center")
        x = cue.x * 720 / 1000 - (bounds[0] + bounds[2]) / 2
        y = cue.y * 1280 / 1000 - (bounds[1] + bounds[3]) / 2
        draw.multiline_text(
            (x, y),
            text,
            font=font,
            fill="white",
            align="center",
            stroke_width=max(2, cue.size_px // 16),
            stroke_fill="black",
        )
        path = work / f"raster{index}.png"
        image.save(path)
        selected[cue.start : cue.end] = [path] * (cue.end - cue.start)
    # Use the image sequencer's exact 30 fps clock. Hard links avoid duplicating raster bytes.
    for index, path in enumerate(selected):
        os.link(path, work / f"cap-{index:04d}.png")
    return True


def _encode(manifest, work, run):
    captions = _caption_images(manifest, work)
    music = (work / "music.f32").exists()
    raw_audio = ["-f", "f32le", "-ar", "48000", "-ac", "2", "-i"]
    inputs = [
        "-f",
        "rawvideo",
        "-pixel_format",
        "yuv420p",
        "-video_size",
        "720x1280",
        "-framerate",
        "30",
        "-i",
        "video.yuv",
        *raw_audio,
        "linked.f32",
    ]
    filters = ["[0:v]setsar=1[v]"]
    if captions:
        inputs += ["-framerate", "30", "-start_number", "0", "-threads", "2", "-i", "cap-%04d.png"]
        filters[0] = "[0:v][2:v]overlay=shortest=1,setsar=1[v]"
    signal = "1:a"
    if music:
        inputs += [*raw_audio, "music.f32"]
        filters.append(f"[1:a][{3 if captions else 2}:a]amix=inputs=2:duration=first:normalize=0[mix]")
        signal = "mix"
    filters.append(f"[{signal}]aeval=clip(val(0)\\,-1\\,1)|clip(val(1)\\,-1\\,1):c=stereo[a]")
    run(
        [
            *FFMPEG,
            *inputs,
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-threads:v",
            "2",
            "-pix_fmt",
            "yuv420p",
            "-g",
            "30",
            "-c:a",
            "aac",
            "-b:a",
            "256k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-movie_timescale",
            "48000",
            "-video_track_timescale",
            "48000",
            "-movflags",
            "+faststart",
            "-fs",
            str(OUTPUT_CAP),
            "candidate.mp4",
        ]
    )


def _fast_start(path: Path) -> bool:
    """Read top-level MP4 box headers without interpreting user-controlled text."""
    total = path.stat().st_size
    seen = False
    with path.open("rb") as file:
        while file.tell() + 8 <= total:
            position = file.tell()
            size = int.from_bytes(file.read(4), "big")
            kind = file.read(4)
            header = 8
            if size == 1:
                size = int.from_bytes(file.read(8), "big")
                header = 16
            if size == 0:
                size = total - position
            if size < header or position + size > total:
                return False
            if kind == b"mdat":
                return seen
            seen |= kind == b"moov"
            file.seek(position + size)
    return False


def _verify(path, count, run):
    size = path.stat().st_size
    if not 0 < size < OUTPUT_CAP or not _fast_start(path):
        raise Problem(422, "RENDER_VERIFICATION_FAILED")
    try:
        data = json.loads(
            run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    *INPUT,
                    "-show_streams",
                    "-show_frames",
                    "-show_entries",
                    "stream=index,codec_name,codec_type,width,height,pix_fmt,sample_aspect_ratio,avg_frame_rate,"
                    "time_base,duration_ts,sample_rate,channels:frame=stream_index,pts,duration,width,height,nb_samples:"
                    "frame_side_data=",
                    "-of",
                    "json",
                    "candidate.mp4",
                ],
                stdout=subprocess.PIPE,
            )
        )
        video, audio = data["streams"]
        pts = Fraction(video["time_base"])
        ats = Fraction(audio["time_base"])
        seconds = Fraction(count, 30)
        frames = [f for f in data["frames"] if f["stream_index"] == video["index"]]
        sounds = [f for f in data["frames"] if f["stream_index"] == audio["index"]]
        if (
            (
                video["codec_type"],
                video["codec_name"],
                video["width"],
                video["height"],
                video["pix_fmt"],
                video["sample_aspect_ratio"],
                video["avg_frame_rate"],
            )
            != ("video", "h264", 720, 1280, "yuv420p", "1:1", "30/1")
            or (audio["codec_type"], audio["codec_name"], int(audio["sample_rate"]), audio["channels"])
            != ("audio", "aac", SAMPLE_RATE, 2)
            or pts * video["duration_ts"] != seconds
            or ats * audio["duration_ts"] != seconds
            or len(frames) != count
            or any(
                f["pts"] * pts != Fraction(i, 30)
                or f["duration"] * pts != Fraction(1, 30)
                or (f["width"], f["height"]) != (720, 1280)
                for i, f in enumerate(frames)
            )
        ):
            raise ValueError("verified video or stream properties differ")
        decoded_samples = 0
        for block in sounds:
            if block["pts"] * ats != Fraction(decoded_samples, SAMPLE_RATE):
                raise ValueError("decoded audio is not continuous")
            decoded_samples += block["nb_samples"]
        samples = count * SAMPLES_PER_FRAME
        if not samples <= decoded_samples < samples + 1024:
            raise ValueError("unexpected AAC padding")
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        raise Problem(422, "RENDER_VERIFICATION_FAILED") from None
    return {
        "width": 720,
        "height": 1280,
        "fps": 30,
        "frame_count": len(frames),
        "audio_samples": samples,
        "decoded_audio_samples": decoded_samples,
        "video_codec": "h264",
        "audio_codec": "aac",
        "sample_rate": SAMPLE_RATE,
        "channels": 2,
        "pixel_format": "yuv420p",
        "duration_seconds": count / 30,
        "size_bytes": size,
        "sha256": _hash(path),
        "fast_start": True,
    }


def render(manifest: RenderManifest, dest: Path, *, timeout: float = 180) -> dict:
    """Render a snapshot in private scratch, then stage the independently probed artifact."""
    start = time.monotonic()
    if not math.isfinite(timeout) or timeout <= 0:
        raise Problem(503, "RENDER_TIMEOUT")
    try:
        if (
            manifest.timeline.sequence[-1].end != manifest.frame_count
            or store.digest(store.canonical(manifest.timeline.model_dump(mode="json"))) != manifest.timeline_digest
        ):
            raise Problem(409, "RENDER_SNAPSHOT_CHANGED")
        if (
            manifest.renderer != VERSION
            or manifest.ffmpeg != _ffmpeg()
            or manifest.font.sha256 != _hash(manifest.font.path)
            or manifest.font.rasterizer != RASTERIZER
        ):
            raise Problem(409, "RENDER_TOOLCHAIN_CHANGED")
        for master in manifest.masters.values():
            if (
                not master.path.is_file()
                or master.path.is_symlink()
                or master.path.stat().st_size != master.bytes
                or _hash(master.path) != master.sha256
            ):
                raise Problem(409, "RENDER_MEDIA_CHANGED", asset_id=master.ref.id)
        budget = manifest.frame_count * (PIXEL_BYTES + 2 * SAMPLES_PER_FRAME * SAMPLE_BYTES) + OUTPUT_CAP + DISK_RESERVE
        if shutil.disk_usage(dest).free < budget:
            raise Problem(503, "RENDER_DISK_LOW")
        with TemporaryDirectory(prefix="encode-", dir=dest) as temporary:
            work = Path(temporary)
            run = _runner(work, timeout - (time.monotonic() - start))
            _render_tracks(manifest, work, run)
            _encode(manifest, work, run)
            candidate = work / "candidate.mp4"
            metadata = _verify(candidate, manifest.frame_count, run)
            with candidate.open("rb") as file:
                os.fsync(file.fileno())
            candidate.replace(dest / "output.mp4")
        return metadata
    except OSError:
        raise Problem(503, "RENDER_STORAGE_UNAVAILABLE") from None
