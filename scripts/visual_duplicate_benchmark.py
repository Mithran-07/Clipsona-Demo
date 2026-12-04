"""Exercise the real registry, analyzer and first cut with tiny authored files and a raw-pixel oracle."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import numpy as np

from cutback.v2 import projects, store
from cutback.v2.analysis import measure
from cutback.v2.analysis.contracts import Selection
from cutback.v2.analysis.equivalence import frame_identity, identities
from cutback.v2.analysis.pipeline import analyze, fingerprint, inventory
from cutback.v2.assets.service import MediaService, Scope
from cutback.v2.planning.contracts import Generate, Preferences
from cutback.v2.planning.planner import plan, transaction, unique_sources
from cutback.v2.projects import Problem

FF = ["ffmpeg", "-nostdin", "-v", "error", "-xerror"]
# Each tuple specifies exact picture, exact sound, retained source count, muted source count.
EXPECTED = {
    "copy": (True, True, 1, 1),
    "remux": (True, True, 1, 1),
    "reencode": (False, True, 2, 2),
    "new_audio": (True, False, 2, 1),
    "silent": (True, False, 2, 1),
    "crop": (False, False, 2, 2),
    "overlap": (False, False, 2, 2),
    "similar_framing": (False, False, 2, 2),
    "shorter": (False, False, 2, 2),
    "reorder": (False, False, 2, 2),
}


def generate(folder):
    folder.mkdir()

    def encode(name, frames):
        h, w = frames.shape[1:3]
        target = folder / (name + ".mp4")
        subprocess.run(
            [
                *FF,
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-s",
                f"{w}x{h}",
                "-r",
                "30",
                "-i",
                "pipe:0",
                "-c:v",
                "libx264",
                "-crf",
                "0",
                "-pix_fmt",
                "yuv420p",
                str(target),
            ],
            input=frames.tobytes(),
            check=True,
        )
        return target

    def convert(name, *args):
        target = folder / (name + ".mp4")
        subprocess.run([*FF, *map(str, args), str(target)], check=True)
        return target

    y, x = np.indices((48, 64))
    frames = np.stack([np.stack([((x + i) % 64) + 30, 30 + y, 30 + x], axis=-1) for i in range(30)]).astype(np.uint8)
    frames[12] += 140
    silent = encode("silent", frames)

    def with_tone(name, hz):
        return convert(
            name,
            "-i",
            silent,
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency={hz}:sample_rate=48000:duration=1",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
        )

    base = with_tone("base", 440)
    copy = folder / "copy.mp4"
    shutil.copyfile(base, copy)
    files = dict(
        base=base,
        copy=copy,
        silent=silent,
        new_audio=with_tone("new_audio", 880),
        remux=convert("remux", "-i", base, "-map", "0", "-c", "copy", "-metadata", "title=remux"),
        reencode=convert("reencode", "-i", base, "-c:v", "libx264", "-crf", "40", "-c:a", "copy"),
        crop=encode("crop", frames[:, :, 8:-8]),
        overlap=encode("overlap", frames[8:24]),
        similar_framing=encode("similar_framing", frames + np.uint8([0, 5, 0])),
        shorter=encode("shorter", frames[:24]),
        reorder=encode("reorder", frames[::-1]),
        reference=encode("reference", np.flip(frames, axis=2)),
    )
    bad = folder / "malformed.mp4"
    bad.write_bytes(b"synthetic invalid media")
    return files, bad


def oracle(path):
    # Independent contiguous raw planes and samples. All authored inputs are one second or shorter.
    def raw(args):
        return subprocess.check_output([*FF, "-i", str(path), *args, "pipe:1"])

    video = raw(["-map", "0:v:0", "-pix_fmt", "yuv420p", "-fps_mode", "passthrough", "-f", "rawvideo"])
    streams = json.loads(
        subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)])
    )["streams"]
    v = next(s for s in streams if s["codec_type"] == "video")
    size = v["width"] * v["height"] * 3 // 2
    frames = [hashlib.sha256(video[i : i + size]).hexdigest() for i in range(0, len(video), size)]
    audio = (
        None
        if not any(s["codec_type"] == "audio" for s in streams)
        else hashlib.sha256(raw(["-vn", "-f", "f32le"])).hexdigest()
    )
    return (v["width"], v["height"], frames), audio


def timed(call, *args):
    t = time.perf_counter()
    value = call(*args)
    return value, (time.perf_counter() - t) * 1000


def evaluate(root):
    files, bad = generate(root / "inputs")
    database = root / "private.sqlite"
    store.initialize(database)
    with store.transaction(database, write=True) as db:
        project = projects.create(db, "w_demo", "Authored equivalents", "local")["id"]
    scope = Scope("local", "w_demo", project)
    media = MediaService(database)
    registered = {}

    def ingest(path):
        with path.open("rb") as f:
            return media.ingest(scope, f, path.name, "video", rights_confirmed=True)

    for name, path in files.items():
        registered[name] = ingest(path)

    def analysis(ref, names):
        select = Selection(
            references=[registered[ref].id], sources=[registered[n].id for n in names], rights_confirmed=True
        )
        key = fingerprint(scope, select, inventory(media, scope, select))
        return analyze(database, scope, select, key, lambda stage: None)

    pixels, sound = oracle(files["base"])
    rows = {}
    for name, expected in EXPECTED.items():
        other, track = oracle(files[name])
        if name in ("overlap", "shorter", "reorder"):
            assert other[2] == {"overlap": pixels[2][8:24], "shorter": pixels[2][:24], "reorder": pixels[2][::-1]}[name]
        bundle, analysis_ms = timed(analysis, "reference", ["base", name])
        assert bundle.profile.references[0].boundaries == [0] and bundle.sources[0].boundaries == [0]
        sig = identities(bundle)
        left, right = (sig[registered[k].id] for k in ("base", name))
        assert (left["picture"] == right["picture"], left["audio"] == right["audio"]) == (
            pixels == other,
            sound == track,
        )
        kept = []
        for audio in ("retain", "mute"):
            selected = list(unique_sources(bundle, audio))
            kept.append(len(selected))
            request = Generate(
                analysis_id="test",
                bundle_id=bundle.bundle_id,
                base_revision=1,
                preferences=Preferences(source_audio=audio, duration_frames=120),
            )
            proposal = plan(bundle, request, "preview")
            supply = len(pixels[2]) if pixels == other else len(pixels[2]) + len(other[2])
            assert proposal == plan(bundle, request, "preview") and proposal.actual_frames == supply
            assert {d.asset_id for d in proposal.decisions} <= {s.metadata.id for s in selected}
            positions = [
                (sig[d.asset_id]["picture"], f) for d in proposal.decisions for f in range(d.src_in, d.src_out)
            ]
            assert len(set(positions)) == len(positions) == proposal.available_frames
            transaction(bundle, proposal)
        result = (pixels == other, sound == track, *kept)
        assert result == expected, (name, result, expected)
        byte_match = files["base"].read_bytes() == files[name].read_bytes()
        assert byte_match == (name == "copy")
        assert len(bundle.sources) == 2 and bool(bundle.sources[0].exact_duplicate_sources) == byte_match
        if result[0]:
            assert any("Exact decoded pictures" in warning for warning in bundle.warnings)
        if result[0] and not result[1]:
            assert any("Source audio differs" in warning for warning in bundle.warnings)
        rows[name] = dict(
            byte_equal=byte_match,
            picture_equal=result[0],
            audio_equal=result[1],
            baseline_kept=1 if byte_match else 2,
            retain=kept[0],
            mute=kept[1],
            analysis_ms=analysis_ms,
            warnings=bundle.warnings,
        )
    try:
        analysis("remux", ["base"])
    except Problem as exc:
        assert exc.code == "REFERENCE_VISUAL_MATCH"
        rows["reference_remux"] = dict(outcome=exc.code)
    else:
        raise AssertionError("reference alias reached planning")
    try:
        ingest(bad)
    except Problem as exc:
        rows["malformed"] = dict(outcome=exc.code)
    else:
        raise AssertionError("malformed upload accepted")
    m = media.metadata(scope, registered["base"].id)
    assert frame_identity(bad, m["original"]) is None
    assert frame_identity(root / "missing.mp4", m["original"]) is None
    chosen = analysis("reference", ["new_audio"])
    assert [s.metadata.id for s in unique_sources(chosen)] == [registered["new_audio"].id]
    # Direct stage samples on identical bounded material, including subprocess startup.
    path = media.resolve(scope, registered["base"].id, "normalized").path
    rgb, decode_ms = timed(measure.images, path, registered["base"])
    _, scene_ms = timed(measure.measures, rgb, 40)
    pair, fingerprint_ms = timed(frame_identity, files["base"], m["original"])
    assert pair and pair == frame_identity(files["base"], m["original"])
    with store.transaction(database) as db:
        assert projects.project_row(db, scope.workspace, scope.project)["head"] == 1
        assert db.execute("SELECT count(*) FROM assets").fetchone()[0] == len(files)
    return dict(
        cases=rows, conform_decode_ms=decode_ms, scene_ms=scene_ms, original_decode_and_fingerprint_ms=fingerprint_ms
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    target = parser.parse_args().output.resolve()
    if target.is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("use a new private directory outside the checkout")
    os.umask(0o077)
    target.mkdir()
    (target / "metrics.json").write_text(json.dumps(evaluate(target), indent=2) + "\n")
