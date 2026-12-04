"""Independent checks over saved JSON and downloaded fixture media. No planner imports."""

import argparse
import json
import subprocess
from pathlib import Path
from statistics import mean, median

import numpy as np

from music_alignment import alignment


def metrics(bundle, draft, truth=None):
    sources = {s["metadata"]["id"]: s for s in bundle["sources"]}
    eligible = {(c["asset_id"], c["id"]): c for s in sources.values() for c in s["candidates"]}
    evidence = {e["id"] for e in bundle["evidence"]}
    seen = set()
    lengths = []
    duplicates = valid = linked = 0
    cursor = 0
    for shot in draft["decisions"]:
        c = eligible.get((shot["asset_id"], shot["candidate_id"]))
        a, b = shot["src_in"], shot["src_out"]
        valid += bool(
            c and c["src_in"] <= a < b <= c["src_out"] and shot["start"] == cursor and shot["end"] == cursor + b - a
        )
        linked += bool(
            c and set(shot["evidence_ids"]) <= evidence and set(c["evidence_ids"]) & set(shot["evidence_ids"])
        )
        frames = {(sources[shot["asset_id"]]["original_sha256"], f) for f in range(a, b)}
        duplicates += len(seen & frames)
        seen.update(frames)
        lengths.append(b - a)
        cursor += b - a
    ref = draft["preferences"]["reference_id"]
    target = [
        n
        for r in bundle["profile"]["references"]
        if ref is None or r["metadata"]["id"] == ref
        for n in r["pacing"]["durations"]
    ]
    timing = alignment([s["end"] for s in draft["decisions"][:-1]], cursor, draft["music"], bundle["music"], truth)
    used = {s["asset_id"] for s in draft["decisions"]}
    supply = sum({s["original_sha256"]: s["metadata"]["frame_count"] for s in sources.values()}.values())
    result = dict(
        shots=len(lengths),
        valid_intervals=valid,
        valid_rate=valid / len(lengths),
        requested=draft["preferences"]["duration_frames"],
        actual=cursor,
        unique_available=supply,
        utilization=len(seen) / supply,
        duplicate_frames=duplicates,
        reference_frames_used=bool(used & set(bundle["inputs"]["references"])),
        median_frames=median(lengths),
        mean_frames=mean(lengths),
        median_distance=abs(median(lengths) - median(target)),
        evidence_complete=linked / len(lengths),
        music_alignment=timing,
        aligned_cuts=timing["near_detected"],
    )
    assert valid == linked == len(lengths) and not duplicates and not result["reference_frames_used"]
    assert cursor == draft["actual_frames"] <= 900
    if draft.get("pipeline") == "conform-analysis/3":
        assert result["aligned_cuts"] == draft["aligned_cuts"]
    return result


def decoded(file, doc):
    def decode(args):
        return subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", str(file), *args, "pipe:1"])

    # Split RGB pixels by fixture's authored frame and color, independent of analysis data.
    rgb = (
        np.frombuffer(
            decode(["-an", "-vf", "crop=2:2:320:640", "-pix_fmt", "rgb24", "-threads", "1", "-f", "rawvideo"]), np.uint8
        )
        .reshape(-1, 4, 3)[:, 0]
        .astype(int)
    )
    labels = {a["id"]: a["label"] for a in doc["assets"]}
    samples = np.frombuffer(decode(["-vn", "-af", "pan=mono|c0=c0", "-f", "f32le"]), "<f4")
    amplitudes = []
    expected = []
    for s in doc["sequence"]:
        tone = labels[s["asset_id"]] == "tone.mp4"
        assert tone or labels[s["asset_id"]] == "quiet.mp4"
        for f in range(s["src_in"], s["src_out"]):
            expected.append([230 if tone else 10, 10 if tone else 230, 230 if (f // 80) % 2 else 10])
        if s["end"] - s["start"] >= 6:
            a = (s["start"] + 2) * 1600
            x = samples[a : a + 3200]
            angle = 2 * np.pi * 440 * np.arange(len(x)) / 48000
            amp = 2 * abs(np.mean(x * np.exp(-1j * angle)))
            active = tone and not s["audio"]["mute"]
            assert amp > 0.02 if active else amp < 0.004, (amp, s)
            amplitudes.append(dict(id=s["id"], tone_expected=active, amplitude=round(float(amp), 6)))
    err = np.abs(rgb - np.array(expected)).max()
    assert err < 14, err
    # Decode a grayscale proxy for white ink: min(R,G,B) excludes all authored backgrounds.
    raw = decode(
        ["-an", "-vf", "crop=640:120:40:900,scale=320:60", "-threads", "1", "-pix_fmt", "rgb24", "-f", "rawvideo"]
    )
    mask = np.frombuffer(raw, np.uint8).reshape(-1, 60, 320, 3).min(axis=3) > 200
    cue = doc["captions"][0]
    ink = np.where(mask.any(axis=(1, 2)))[0].tolist()
    assert ink == list(range(cue["start"], cue["end"]))
    cols = np.where(mask[cue["start"]].any(axis=0))[0]

    # Verify the independent music bus at the first authored pulse and after the last.
    def band(start):
        x = samples[start : start + 1200]
        return float(2 * abs(np.mean(x * np.exp(-2j * np.pi * 240 * np.arange(len(x)) / 48000))))

    bed_on, bed_off = band(12000), band(5 * 48000)
    assert bed_on > 0.015 and bed_off < 0.004, (bed_on, bed_off)
    return dict(
        frames=len(rgb),
        max_color_error=int(err),
        source_audio=amplitudes,
        bed_240hz=[bed_on, bed_off],
        caption_frames=[ink[0], ink[-1] + 1],
        caption_width=int(cols[-1] - cols[0] + 1),
        audio_samples=len(samples),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["metrics", "decode"])
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("--truth", type=Path, help="JSON array of independently labeled music source frames")
    a = parser.parse_args()
    arg = json.loads(a.second.read_text())
    print(
        json.dumps(
            metrics(json.loads(a.first.read_text()), arg, json.loads(a.truth.read_text()) if a.truth else None)
            if a.mode == "metrics"
            else decoded(a.first, arg)
        )
    )
