"""One 30 fps source clock for editing and preview. No timeline composition."""

from fractions import Fraction
from pathlib import Path

from ..projects import Problem
from .probe import INPUT, Limits, check_video, decode, dimensions, run, ticks

TRANSFORM = "edit-conform/1"
VIDEO = ["-c:v", "libx264", "-threads:v", "2", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-g", "30"]
AAC = ["-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2"]


def frame_map(directory, source, count):
    """FFmpeg records decoder metadata *on the frame actually given to the encoder*."""
    pts = source["pts"]
    source_tb = Fraction(source["time_base"])
    lines = (directory / "encoder.map").read_text().splitlines()
    if len(lines) != count:
        raise Problem(422, "INCOMPLETE_ENCODER_MAP")
    mapped = []
    for n, line in enumerate(lines):
        output_no, source_no, timestamp, tb = line.split()
        if source_no == "N/A" or timestamp == "N/A" or tb in ("N/A", "0/0"):
            mapped.append(None)
            continue
        idx = int(source_no)
        if int(output_no) == n and 0 <= idx < len(pts) and Fraction(tb) * int(timestamp) == source_tb * pts[idx]:
            mapped.append(pts[idx])
        else:
            mapped.append(None)  # No verified input identity for this output.
    return {
        "time_base": str(source_tb),
        "conform_frame_to_source_pts": mapped,
        "unmapped_frames": mapped.count(None),
        "fallback_clock": "conform frame / 30",
    }


def prepare(directory: Path, kind: str, limits: Limits):
    source = decode(directory, "original", limits, expected_kind=kind)
    v, a = source["video"], source["audio"]
    commands = []

    def encode(src, options, destination, size):
        cmd = [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-v",
            "error",
            "-xerror",
            "-filter_threads",
            "2",
            "-max_alloc",
            "268435456",
            "-copyts",
            *INPUT,
            "-i",
            src,
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            *options,
            "-fs",
            str(size),
            destination,
        ]
        commands.append(cmd)
        run(cmd, directory, limits.encode_timeout)
        if (directory / destination).stat().st_size >= size:
            raise Problem(413, "DERIVATIVE_SIZE_LIMIT")

    if v:
        count = ticks(v["span"])
        w, h = dimensions(v, 1280)
        options = [
            "-map",
            "0:v:0",
            "-vf",
            f"setpts=PTS-STARTPTS,fps=30:start_time=0:round=up:eof_action=pass,scale={w}:{h},setsar=1",
            *VIDEO,
            "-crf",
            "18",
            "-fps_mode:v",
            "passthrough",
            "-stats_enc_pre:v",
            "encoder.map",
            "-stats_enc_pre_fmt:v",
            "{n} {ni} {ptsi} {tbi}",
        ]
        if a:
            origin = Fraction(v["time_base"]) * v["first_pts"]
            options += [
                "-map",
                "0:a:0",
                "-af",
                f"asetpts=PTS-({origin})/TB,aresample=48000:async=1:first_pts=0,apad,atrim=end_sample={1600 * count}",
                *AAC,
            ]
        else:
            options += ["-an"]
        encode("original", [*options, "-movflags", "+faststart"], "master.mp4", limits.master_bytes)
        master = decode(directory, "master.mp4", limits)
        check_video(master["video"], count)
        if (w, h) != (master["video"]["width"], master["video"]["height"]):
            raise Problem(422, "CONFORM_SIZE_MISMATCH")
        mapping = frame_map(directory, v, count)
        (directory / "encoder.map").unlink()
        pw, ph = dimensions(master["video"], 480)
        encode(
            "master.mp4",
            [
                "-map",
                "0:v:0",
                "-map",
                "0:a:0?",
                "-vf",
                f"scale={pw}:{ph},setsar=1",
                *VIDEO,
                "-crf",
                "26",
                "-fps_mode:v",
                "passthrough",
                "-c:a",
                "copy",
                "-movflags",
                "+faststart",
            ],
            "preview.mp4",
            limits.preview_bytes,
        )
        preview = decode(directory, "preview.mp4", limits)
        check_video(preview["video"], count)
        if (pw, ph) != (preview["video"]["width"], preview["video"]["height"]):
            raise Problem(422, "PREVIEW_SIZE_MISMATCH")
        count = master["video"]["frame_count"]
        samples = count * 1600
    else:
        encode(
            "original",
            [
                "-map",
                "0:a:0",
                "-af",
                "asetpts=PTS-STARTPTS,aresample=48000:async=1:first_pts=0",
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
            ],
            "master.wav",
            limits.master_bytes,
        )
        master = decode(directory, "master.wav", limits)
        samples = master["audio"]["decoded_samples"]
        count = (samples + 1599) // 1600
        encode("master.wav", ["-map", "0:a:0", *AAC, "-movflags", "+faststart"], "preview.m4a", limits.preview_bytes)
        preview = decode(directory, "preview.m4a", limits)
        mapping = {"clock": "48 kHz conform sample", "samples_per_project_frame": 1600, "sample_count": samples}
    for derived in (master, preview):
        audio = derived["audio"]
        if bool(audio) != bool(a) or (
            audio
            and (
                int(audio["sample_rate"]) != 48000
                or audio["channels"] != 2
                or audio["first_pts"] != 0
                or abs(audio["decoded_samples"] - samples) > 1024
            )
        ):
            raise Problem(422, "AUDIO_CONFORM_MISMATCH")
    if not v and abs(Fraction(samples, 48000) - Fraction(a["span"])) > Fraction(1, 20):
        raise Problem(422, "INCOMPLETE_AUDIO")
    build = run(["ffmpeg", "-version"], directory, limits.probe_timeout).splitlines()[0].decode()
    return {
        "transform": TRANSFORM,
        "ffmpeg": build,
        "commands": commands,
        "original": source,
        "normalized": master,
        "preview": preview,
        "mapping": mapping,
    }, count
