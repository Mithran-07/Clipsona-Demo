"""Local CP4-A intake and independent measurements. No application or provider imports."""

import argparse
import hashlib
import json
import subprocess
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path, PurePosixPath
from statistics import mean, median
from typing import Annotated, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from music_alignment import alignment

FPS = 30
MAX_FRAMES = 900
ROLE_FOLDER = {"reference": "references", "original": "originals", "music": "music"}
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Gain = Annotated[int, Field(ge=0, le=1000)]
Text = Annotated[str, Field(min_length=1, max_length=1000)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Permission(Record):
    basis: Literal["self_recorded", "explicit_permission", "license", "synthetic"]
    evidence_ref: Text
    confirmed_for_local_edit_and_review: Literal[True]


class Asset(Record):
    role: Literal["reference", "original", "music"]
    path: str
    sha256: Digest
    permission: Permission
    lighting: Text
    camera_motion: Text
    editing_characteristics: Text

    @field_validator("path")
    @classmethod
    def relative_media(cls, value):
        path = PurePosixPath(value)
        if (
            path.is_absolute()
            or len(path.parts) < 2
            or ".." in path.parts
            or "\\" in value
            or str(path) != value
            or path.suffix.lower() not in {".mp4", ".mov", ".m4a", ".wav"}
        ):
            raise ValueError("use a clean relative local .mp4, .mov, .m4a or .wav path")
        return value


class MusicPreference(Record):
    include: bool = False
    gain_milli: Gain = 300
    offset_frames: Annotated[int, Field(ge=0)] = 0
    align_pulses: bool = False


class Manifest(Record):
    schema_version: Literal[1]
    dataset_id: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
    category: Literal["product", "travel-lifestyle", "talking-head", "food-local-business", "event-highlight"]
    media_kind: Literal["real", "synthetic"]
    assets: Annotated[list[Asset], Field(min_length=2, max_length=11)]
    creative_brief: Text
    target_frames: Annotated[int, Field(ge=1, le=MAX_FRAMES)]
    reference_preference: Literal["single", "blend"]
    reference_path: str | None = None
    pace: Literal["reference", "faster", "slower"] = "reference"
    source_audio: Literal["retain", "mute"]
    source_gain_milli: Gain = 1000
    music: MusicPreference
    opening_caption: Annotated[str, Field(max_length=160)] = ""
    expected_characteristics: Annotated[list[Text], Field(min_length=1, max_length=20)]

    @model_validator(mode="after")
    def scenario(self):
        roles = Counter(a.role for a in self.assets)
        min_originals = 5 if self.media_kind == "real" else 1
        if not (1 <= roles["reference"] <= 2 and min_originals <= roles["original"] <= 8 and roles["music"] <= 1):
            raise ValueError("need 1–2 references, 5–8 originals (1–8 synthetic), and at most one music asset")
        if len({PurePosixPath(a.path).name for a in self.assets}) != len(self.assets):
            raise ValueError("asset basenames must be unique for Studio label matching")
        if any(PurePosixPath(a.path).parts[0] != ROLE_FOLDER[a.role] for a in self.assets):
            raise ValueError("place assets in the folder for their role")
        if any((a.permission.basis == "synthetic") != (self.media_kind == "synthetic") for a in self.assets):
            raise ValueError("asset permission basis and dataset media kind disagree")
        refs = {a.path for a in self.assets if a.role == "reference"}
        if self.reference_preference == "single" and self.reference_path not in refs:
            raise ValueError("single reference preference requires a reference asset path")
        if self.reference_preference == "blend" and (self.reference_path is not None or len(refs) != 2):
            raise ValueError("blending requires two references and no selected path")
        if (self.music.include and not roles["music"]) or (
            not self.music.include and (self.music.offset_frames or self.music.align_pulses)
        ):
            raise ValueError("music preferences require an included music asset")
        return self


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(args):
    return subprocess.run(args, capture_output=True, check=True, timeout=90).stdout


def probe(path, *, count=False):
    command = ["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-format_whitelist", "mov,wav"]
    if count:
        command += ["-count_frames"]
    return json.loads(run([*command, "-show_streams", "-show_format", "-of", "json", str(path)]))


def inspect_assets(root, manifest):
    records = []
    ref_digests = {a.sha256 for a in manifest.assets if a.role == "reference"}
    for item in manifest.assets:
        path = (root / item.path).resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("asset must be a file inside the manifest directory")
        if digest(path) != item.sha256:
            raise ValueError(f"asset checksum mismatch: {item.path}")
        if item.role == "original" and item.sha256 in ref_digests:
            raise ValueError("an original contains the exact same bytes as a reference")
        media = probe(path)
        video = next((s for s in media["streams"] if s["codec_type"] == "video"), None)
        audio = next((s for s in media["streams"] if s["codec_type"] == "audio"), None)
        if (item.role == "music" and (video or not audio)) or (item.role != "music" and not video):
            raise ValueError(f"stream type does not match role: {item.path}")
        records.append(
            {
                "path": item.path,
                "role": item.role,
                "sha256": item.sha256,
                "duration_seconds": float(media["format"]["duration"]),
                "dimensions": [video["width"], video["height"]] if video else None,
                "average_fps": video.get("avg_frame_rate") if video else None,
                "has_audio": bool(audio),
                "lighting": item.lighting,
                "camera_motion": item.camera_motion,
                "editing_characteristics": item.editing_characteristics,
            }
        )
    return records


def measure_timeline(manifest, bundle, doc, truth=None):
    if (doc["workspace_id"], doc["project_id"]) != (bundle["workspace_id"], bundle["project_id"]):
        raise ValueError("timeline and analysis belong to different projects")
    names = {PurePosixPath(a.path).name: a for a in manifest.assets}
    sources = {s["metadata"]["id"]: s for s in bundle["sources"]}
    refs = bundle["profile"]["references"]
    ref_ids = {r["metadata"]["id"] for r in refs}
    for source in sources.values():
        item = names.get(source["metadata"]["label"])
        if not item or item.role != "original" or item.sha256 != source["original_sha256"]:
            raise ValueError("source registry labels and original byte digests must match the manifest")
    if {r["metadata"]["label"] for r in refs} != {
        PurePosixPath(a.path).name for a in manifest.assets if a.role == "reference"
    }:
        raise ValueError("reference registry labels must match the manifest")
    if manifest.reference_preference == "single":
        selected = PurePosixPath(manifest.reference_path).name
        refs = [r for r in refs if r["metadata"]["label"] == selected]
    reference_lengths = [n for r in refs for n in r["pacing"]["durations"]]
    factor = {"reference": 1, "faster": 0.75, "slower": 1.5}[manifest.pace]
    target_median = median(max(1, round(n * factor)) for n in reference_lengths)
    lengths, invalid, leakage, audio_requests = [], [], [], []
    seen_frames, seen_intervals = set(), set()
    repeated_frames = exact_intervals = unverified = 0
    end = 0
    for shot in doc["sequence"]:
        sid, aid, start, stop = (shot[k] for k in ("id", "asset_id", "src_in", "src_out"))
        length = stop - start
        valid_clock = shot["start"] == end and shot["end"] == end + length and length > 0
        end = shot["end"]
        lengths.append(length)
        if aid in ref_ids:
            leakage.append(sid)
        source = sources.get(aid)
        if not source:
            unverified += 1
        if not valid_clock or (source and not 0 <= start < stop <= source["metadata"]["frame_count"]):
            invalid.append(sid)
        if not source or sid in invalid:
            continue
        sha = source["original_sha256"]
        interval = (sha, start, stop)
        exact_intervals += interval in seen_intervals
        seen_intervals.add(interval)
        frames = {(sha, frame) for frame in range(start, stop)}
        repeated_frames += len(seen_frames & frames)
        seen_frames.update(frames)
        if source["metadata"]["has_audio"]:
            audio_requests.append(
                {
                    "clip_id": sid,
                    "mute": shot["audio"]["mute"],
                    "gain_milli": shot["audio"]["gain_milli"],
                    "matches_manifest": (
                        shot["audio"]["mute"] == (manifest.source_audio == "mute")
                        and shot["audio"]["gain_milli"] == manifest.source_gain_milli
                    ),
                }
            )
    unique_supply = sum({s["original_sha256"]: s["metadata"]["frame_count"] for s in sources.values()}.values())
    music, evidence = doc.get("music"), bundle.get("music")
    timing = alignment([s["end"] for s in doc["sequence"][:-1]], end, music, evidence, truth)
    aligned = (
        None
        if timing["near_detected"] is None
        else {"aligned_cuts": timing["near_detected"], "cuts": timing["active_cuts"]}
    )
    captions = [
        {"start": c["start"], "end": c["end"], "within_duration": 0 <= c["start"] < c["end"] <= end}
        for c in doc["captions"]
    ]
    return {
        "timeline_frames": end,
        "target_error_frames": end - manifest.target_frames,
        "invalid_source_intervals": invalid,
        "unverified_source_intervals": unverified,
        "reference_asset_leakage": leakage,
        "repeated_source_frames": repeated_frames,
        "exact_duplicate_intervals": exact_intervals,
        "original_coverage": len(seen_frames) / unique_supply if unique_supply else None,
        "shot_duration_frames": lengths,
        "duration_histogram_frames": dict(sorted(Counter(lengths).items())),
        "median_shot_frames": median(lengths) if lengths else None,
        "mean_shot_frames": mean(lengths) if lengths else None,
        "cuts_per_10s": (len(lengths) - 1) * FPS * 10 / end if lengths and end > 0 else None,
        "reference_median_frames": median(reference_lengths),
        "pace_adjusted_reference_median_frames": target_median,
        "reference_pacing_absolute_error_frames": abs(median(lengths) - target_median) if lengths else None,
        "source_audio_timeline_settings": audio_requests,
        "music_timeline_settings": music,
        "music_matches_manifest": bool(
            music
            and not music["mute"]
            and music["src_in"] == manifest.music.offset_frames
            and music["gain_milli"] == manifest.music.gain_milli
        )
        if manifest.music.include
        else not music,
        "beat_alignment_within_two_frames": aligned,
        "music_alignment": timing,
        "caption_intervals": captions,
    }


def measure_export(path, frames, target):
    media = probe(path, count=True)
    video = next(s for s in media["streams"] if s["codec_type"] == "video")
    audio = next((s for s in media["streams"] if s["codec_type"] == "audio"), None)
    count = int(video["nb_read_frames"])
    duration = float(media["format"]["duration"])
    if count > MAX_FRAMES or duration > MAX_FRAMES / FPS + 0.1:
        raise ValueError("export exceeds TimelineV1 render bounds")
    result = {
        "sha256": digest(path),
        "decoded_frames": count,
        "duration_seconds": duration,
        "duration_error_seconds": duration - target / FPS,
        "timeline_frame_error": count - frames,
        "width": video["width"],
        "height": video["height"],
        "average_fps": str(Fraction(video["avg_frame_rate"])),
        "audio_sample_peak": None,
        "samples_at_or_above_full_scale": None,
    }
    if audio:
        raw = run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-format_whitelist",
                "mov",
                "-i",
                str(path),
                "-vn",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-f",
                "f32le",
                "pipe:1",
            ]
        )
        values = np.abs(np.frombuffer(raw, dtype="<f4"))
        if values.size:
            result["audio_sample_peak"] = float(values.max())
            result["samples_at_or_above_full_scale"] = int(np.count_nonzero(values >= 1.0))
    return result


def compare(before, after):
    if (before["workspace_id"], before["project_id"]) != (after["workspace_id"], after["project_id"]):
        raise ValueError("compare revisions of the same project")
    left, right = ({shot["id"]: shot for shot in doc["sequence"]} for doc in (before, after))
    common = left.keys() & right.keys()
    same_source = [sid for sid in common if left[sid]["asset_id"] == right[sid]["asset_id"]]
    return {
        "revisions": [before["revision"], after["revision"]],
        "added": len(right.keys() - left.keys()),
        "removed": len(left.keys() - right.keys()),
        "replaced_same_id": len(common) - len(same_source),
        "trimmed_same_id": sum(
            (left[i]["src_in"], left[i]["src_out"]) != (right[i]["src_in"], right[i]["src_out"]) for i in same_source
        ),
        "common_clips_reordered": sum(
            a != b for a, b in zip((i for i in left if i in common), (i for i in right if i in common), strict=True)
        ),
        "source_audio_settings_changed": sum(left[i]["audio"] != right[i]["audio"] for i in common),
        "caption_lane_changed": before["captions"] != after["captions"],
        "music_lane_changed": before["music"] != after["music"],
        "operation_count": None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="mode", required=True)
    subs.add_parser("schema")
    subs.add_parser("inspect").add_argument("manifest", type=Path)
    measure = subs.add_parser("measure")
    for name in ("manifest", "bundle", "timeline", "mp4"):
        measure.add_argument(name, type=Path)
    measure.add_argument("--truth", type=Path, help="JSON array of independently labeled music source frames")
    difference = subs.add_parser("compare")
    difference.add_argument("before", type=Path)
    difference.add_argument("after", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "schema":
            result = {"$schema": "https://json-schema.org/draft/2020-12/schema", **Manifest.model_json_schema()}
        elif args.mode == "compare":
            result = compare(read_json(args.before), read_json(args.after))
        else:
            path = args.manifest.resolve(strict=True)
            manifest = Manifest.model_validate(read_json(path))
            result = {
                "dataset_id": manifest.dataset_id,
                "media_kind": manifest.media_kind,
                "assets": inspect_assets(path.parent, manifest),
            }
            if args.mode == "measure":
                result["timeline"] = t = measure_timeline(
                    manifest,
                    read_json(args.bundle),
                    read_json(args.timeline),
                    read_json(args.truth) if args.truth else None,
                )
                result["export"] = measure_export(
                    args.mp4.resolve(strict=True), t["timeline_frames"], manifest.target_frames
                )
                result["unavailable"] = {
                    "decoded_source_identity": "Requires fixture markers, independent source comparison, or manual review.",
                    "isolated_source_and_music_levels": "A mixed stereo stream cannot prove individual source or bed levels.",
                    "visible_caption_timing": "Requires synthetic pixel oracle or independent frame review.",
                    "human_quality": "Requires a human review scorecard.",
                }
        print(json.dumps(result, indent=2, allow_nan=False))
    except ValidationError as exc:
        print(f"Invalid manifest ({exc.error_count()} errors): {exc.errors(include_input=False)}", file=sys.stderr)
        return 2
    except (KeyError, ValueError, OSError, subprocess.SubprocessError, StopIteration) as exc:
        print(f"Evaluation could not complete: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
