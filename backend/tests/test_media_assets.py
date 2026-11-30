"""Decode real synthetic fixtures; independently check pixels, sound, clocks and ownership."""

import hashlib
import io
import subprocess
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from cp1b_fixtures import setup
from cutback.v2 import projects, store
from cutback.v2.assets.probe import Limits
from cutback.v2.assets.service import OWNED, MediaService, Scope
from cutback.v2.projects import Problem
from cutback.v2.timeline import MediaRef, TimelineV1, manual_provenance


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    directory = tmp_path_factory.mktemp("cp1-b") / "demo"
    result = setup(directory)
    return (
        directory,
        MediaService(directory / "registry.sqlite"),
        Scope("local", "w_demo", result["project_id"]),
        result["assets"],
    )


def samples(path):
    data = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "48000", "-f", "f32le", "-"]
    )
    return np.frombuffer(data, dtype="<f4")


def peak(signal):
    return round(np.argmax(abs(np.fft.rfft(signal * np.hanning(len(signal))))) * 48000 / len(signal))


def picture(path, frame):
    data = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(path),
            "-an",
            "-vf",
            f"select=eq(n\\,{frame}),scale=32:32",
            "-frames:v",
            "1",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    return np.frombuffer(data, dtype=np.uint8).reshape(32, 32, 3).astype(int)


@pytest.mark.parametrize("name", ["a", "b", "short", "vfr", "rotate", "offset", "fast", "music"])
def test_verified_registry_and_original(media, name):
    directory, service, scope, records = media
    ref = MediaRef.model_validate(records[name]["ref"])
    manifest = service.metadata(scope, ref.id)
    source = next((directory / "inputs").glob(name + ".*"))
    preserved = service.resolve(scope, ref.id, "source")
    assert preserved.path.read_bytes() == source.read_bytes()
    assert hashlib.sha256(source.read_bytes()).hexdigest() == manifest["original_sha256"]
    assert preserved.size == manifest["original_bytes"]
    with store.transaction(service.database) as db:
        assert projects.asset(db, scope.workspace, scope.project, ref.id) == ref
    for variant, details in [("proxy", "preview"), ("normalized", "normalized")]:
        resolved = service.resolve(scope, ref.id, variant)
        if name == "music":
            assert ref.has_audio and ref.frame_count == 15 and ref.width is ref.height is None
            assert peak(samples(resolved.path)[2400:21600]) == 880
        else:
            video = manifest[details]["video"]
            clock = Fraction(video["time_base"])
            assert [pts * clock for pts in video["pts"]] == [Fraction(i, 30) for i in range(ref.frame_count)]
            assert ref.frame_count == (6 if name == "short" else 12)
            assert bool(manifest[details]["audio"]) == ref.has_audio == (name in ("a", "rotate", "offset"))
            assert resolved.mime == "video/mp4"
            assert resolved.path.read_bytes().index(b"moov") < resolved.path.read_bytes().index(b"mdat")
            if name == "b" and variant == "proxy":
                assert (video["width"], video["height"]) == (480, 270)
            if variant == "normalized":
                assert (ref.width, ref.height) == (video["width"], video["height"])


@pytest.mark.parametrize("variant", ["normalized", "proxy"])
def test_marker_audio_offset_and_same_filename(media, variant):
    _, service, scope, records = media

    def path(name):
        return service.resolve(scope, records[name]["ref"]["id"], variant).path

    a, b = [records[n]["ref"] for n in ("a", "b")]
    assert a["label"] == b["label"] and a["id"] != b["id"]
    assert path("a") != path("b")
    assert picture(path("a"), 5)[16, 16, 0] > 210
    assert picture(path("a"), 6)[16, 16, 2] > 210
    assert picture(path("b"), 6)[16, 16, 1] > 210
    assert peak(samples(path("a"))[2400:16800]) == 440
    offset = samples(path("offset"))
    assert max(abs(offset[1000:8500])) < 0.001
    assert peak(offset[10800:18000]) == 440
    assert max(abs(offset[10800:18000])) > 0.05
    # Autorotation moves the white upper-left patch to the lower-left.
    rot = picture(path("rotate"), 0)
    assert min(rot[29, 2]) > 210 and rot[2, 2, 1] < 60


def test_frame_mapping_and_rotation_sar(media):
    _, s, scope, r = media

    def meta(name):
        return s.metadata(scope, r[name]["ref"]["id"])

    assert (r["rotate"]["ref"]["width"], r["rotate"]["ref"]["height"]) == (64, 96)
    assert (r["fast"]["ref"]["width"], r["fast"]["ref"]["height"]) == (128, 48)
    assert abs(meta("rotate")["original"]["video"]["rotation"]) == 90
    v = meta("vfr")
    assert v["original"]["video"]["variable_intervals"]
    mapping = v["mapping"]
    assert mapping["unmapped_frames"] == 0
    assert [Fraction(mapping["time_base"]) * t * 30 for t in mapping["conform_frame_to_source_pts"]] == [
        0,
        1,
        1,
        3,
        4,
        4,
        4,
        4,
        4,
        9,
        9,
        11,
    ]
    fast = meta("fast")
    assert len(fast["original"]["video"]["pts"]) == 24
    assert len(set(fast["mapping"]["conform_frame_to_source_pts"])) == 12
    offset = meta("offset")["mapping"]
    assert offset["conform_frame_to_source_pts"][0] * Fraction(offset["time_base"]) == 2


def test_job_policy_and_timeline(media):
    _, svc, scope, r = media
    small = r["short"]["ref"]
    with store.transaction(svc.database, write=True) as db:
        doc = projects.version(db, scope.workspace, scope.project, 1).model_dump()
        doc["assets"] = [small]
        doc["sequence"] = [
            dict(
                id="shot",
                asset_id=small["id"],
                src_in=0,
                src_out=6,
                start=0,
                end=6,
                audio={"mute": False, "gain_milli": 1000},
                provenance=manual_provenance("shot").model_dump(),
            )
        ]
        assert (
            projects.save(db, scope.workspace, scope.project, "local", 1, TimelineV1.model_validate(doc))
            .sequence[0]
            .end
            == 6
        )
    ids = [r[n]["ref"]["id"] for n in ("a", "b")]
    svc.check_ai_inputs(scope, ids)
    for policy in [Limits(job_seconds=0.5), Limits(job_bytes=8000)]:
        with pytest.raises(Problem, match="JOB_INTAKE_LIMIT"):
            MediaService(svc.database, policy).check_ai_inputs(scope, ids)


def test_ownership_and_range(media):
    _, svc, scope, r = media
    a = r["a"]["ref"]["id"]
    with store.transaction(svc.database, write=True) as db:
        other = projects.create(db, "w_demo", "Sibling", "local")["id"]
        db.execute("INSERT INTO workspaces VALUES('foreign','Other')")
    for invalid in [
        replace(scope, workspace="foreign"),
        replace(scope, project=other),
        replace(scope, actor="no_actor"),
    ]:
        with pytest.raises(Problem) as failure:
            svc.stream(invalid, a, "proxy", "bytes=10-99")
        assert failure.value.status == 404
    full = svc.stream(scope, a, "proxy")
    data = b"".join(full.chunks())
    for query, expected in [("bytes=10-99", data[10:100]), ("bytes=-30", data[-30:]), ("bytes=200-", data[200:])]:
        part = svc.stream(scope, a, "proxy", query)
        assert part.partial and b"".join(part.chunks()) == expected
        assert int(part.headers["Content-Length"]) == len(expected)
    with pytest.raises(Problem, match="INVALID_RANGE"):
        svc.stream(scope, a, "proxy", "bytes=999999999-")
    with pytest.raises(Problem, match="INVALID_VARIANT"):
        svc.resolve(scope, a, "other")
    assert svc.resolve(scope, r["offset"]["ref"]["id"], "source").mime == "video/quicktime"


@pytest.fixture
def empty_registry(tmp_path):
    path = tmp_path / "state.sqlite"
    store.initialize(path)
    with store.transaction(path, write=True) as db:
        p = projects.create(db, "w_demo", "Empty", "local")["id"]
    return MediaService(path), Scope("local", "w_demo", p)


@pytest.mark.parametrize(
    ("policy", "input_name", "reason"),
    [
        (Limits(), "bad.mp4", "MEDIA_DECODE_FAILED"),
        (Limits(file_bytes=50), "short.mp4", "FILE_LIMIT"),
        (Limits(manual_seconds=0.1), "a.mp4", "MEDIA_DURATION_LIMIT"),
        (Limits(encode_timeout=0.0001), "a.mp4", "MEDIA_TIMEOUT"),
        (Limits(project_bytes=100), "a.mp4", "MEDIA_QUOTA"),
        (Limits(workspace_bytes=100), "a.mp4", "MEDIA_QUOTA"),
        (Limits(), "empty", "EMPTY_MEDIA"),
        (Limits(max_assets=0), "a.mp4", "MEDIA_QUOTA"),
    ],
)
def test_refusal_cleanup(empty_registry, media, policy, input_name, reason):
    svc, scope = empty_registry
    service = MediaService(svc.database, policy)
    with io.BytesIO() if input_name == "empty" else (media[0] / "inputs" / input_name).open("rb") as stream:
        with pytest.raises(Problem, match=reason):
            service.ingest(scope, stream, input_name, "video", rights_confirmed=True)
    assert not [p for p in svc.root.iterdir() if p.is_dir()]
    with store.transaction(svc.database) as db:
        assert db.execute("SELECT count(*) FROM assets").fetchone()[0] == 0


@pytest.mark.parametrize("where", ["rename", "commit"])
def test_atomic_publish(empty_registry, media, monkeypatch, where):
    svc, scope = empty_registry
    original_register = store.register_asset

    def defer_fk_failure(db, w, p, ref):
        key = original_register(db, w, p, ref)
        db.execute("UPDATE projects SET head=444 WHERE workspace_id=? AND id=?", (w, p))
        return key

    def fail_rename(*_):
        raise OSError("simulated publication failure")

    if where == "commit":
        monkeypatch.setattr(store, "register_asset", defer_fk_failure)
    else:
        monkeypatch.setattr(Path, "rename", fail_rename)
    with (media[0] / "inputs" / "short.mp4").open("rb") as source:
        with pytest.raises(Problem, match="MEDIA_STORAGE_UNAVAILABLE"):
            svc.ingest(scope, source, "clip", "video", rights_confirmed=True)
    assert not [p for p in svc.root.iterdir() if p.is_dir()]
    with store.transaction(svc.database) as db:
        assert db.execute("SELECT count(*) FROM assets").fetchone()[0] == 0


def test_orphan_cleanup(media):
    _, svc, scope, records = media
    live = svc.resolve(scope, records["a"]["ref"]["id"], "proxy").path
    for key in ("stage-" + "d" * 32, "e" * 32):
        orphan = svc.root / key
        orphan.mkdir()
        (orphan / "owner").write_text(OWNED)
    unrelated = svc.root / ("a" * 32)
    unrelated.mkdir()
    (unrelated / "note").write_text("outside engine")
    with svc._worker(), pytest.raises(Problem, match="MEDIA_WORKER_BUSY"):
        svc.cleanup()
    assert svc.cleanup() == 2
    assert svc.cleanup() == 0 and live.exists() and (unrelated / "note").exists()


def test_rights_role_and_kind(empty_registry, media):
    service, scope = empty_registry
    with pytest.raises(Problem, match="MEDIA_RIGHTS_REQUIRED"):
        service.ingest(scope, io.BytesIO(b""), "private", "video", rights_confirmed=False)
    with (media[0] / "inputs/music.wav").open("rb") as source, pytest.raises(Problem, match="MEDIA_KIND_MISMATCH"):
        service.ingest(scope, source, "misleading.mp4", "video", rights_confirmed=True)
    with store.transaction(service.database, write=True) as db:
        db.execute("UPDATE memberships SET role='viewer' WHERE workspace_id='w_demo'")
    with pytest.raises(Problem, match="EDITOR_REQUIRED"):
        service.ingest(scope, io.BytesIO(b""), "private", "video", rights_confirmed=True)
    assert not [p for p in service.root.iterdir() if p.is_dir()]
