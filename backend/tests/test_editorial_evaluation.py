import hashlib

import pytest
from pydantic import ValidationError

from editorial_evaluation import Asset, Manifest, compare, inspect_assets, measure_timeline


def file(role, name, data):
    return {
        "role": role,
        "path": name,
        "sha256": hashlib.sha256(data).hexdigest(),
        "permission": {"basis": "synthetic", "evidence_ref": "fixture", "confirmed_for_local_edit_and_review": True},
        "lighting": "Authored.",
        "camera_motion": "Static.",
        "editing_characteristics": "Markers.",
    }


@pytest.fixture
def manifest():
    return Manifest.model_validate(
        {
            "schema_version": 1,
            "dataset_id": "test",
            "category": "product",
            "media_kind": "synthetic",
            "assets": [file("reference", "references/r.mp4", b"ref"), file("original", "originals/a.mp4", b"source")],
            "creative_brief": "Test",
            "target_frames": 30,
            "reference_preference": "single",
            "reference_path": "references/r.mp4",
            "source_audio": "retain",
            "music": {},
            "expected_characteristics": ["Test markers."],
        }
    )


@pytest.mark.parametrize("unsafe", ["../a.mp4", "/local/a.mp4", "originals/./a.mp4", "originals\\a.mp4"])
def test_manifest_rejects_unsafe_or_ambiguous_relative_paths(unsafe):
    with pytest.raises(ValidationError):
        Asset.model_validate(file("original", unsafe, b"source"))


def test_manifest_rejects_unconfirmed_permission(manifest):
    obj = manifest.model_dump()
    obj["assets"][0]["permission"]["confirmed_for_local_edit_and_review"] = False
    with pytest.raises(ValidationError):
        Manifest.model_validate(obj)


def test_intake_rejects_external_symlink_and_changed_bytes(manifest, tmp_path):
    root = tmp_path / "scenario"
    (root / "references").mkdir(parents=True)
    outside = tmp_path / "outside.mp4"
    outside.write_bytes(b"ref")
    ref = root / "references/r.mp4"
    ref.symlink_to(outside)
    with pytest.raises(ValueError, match="inside"):
        inspect_assets(root, manifest)
    ref.unlink()
    ref.write_bytes(b"modified")
    with pytest.raises(ValueError, match="checksum"):
        inspect_assets(root, manifest)


def test_timeline_checks_repeated_intervals_and_reports_leakage(manifest):
    analysis = {
        "project_id": "p",
        "workspace_id": "w",
        "profile": {
            "references": [{"metadata": {"label": "r.mp4", "id": "r"}, "pacing": {"durations": [10, 10]}}],
        },
        "sources": [
            {
                "metadata": {"label": "a.mp4", "id": "a", "has_audio": True, "frame_count": 16},
                "original_sha256": manifest.assets[1].sha256,
            }
        ],
        "music": None,
    }
    seq = []
    for i, aid in enumerate(("a", "a", "r")):
        seq.append(
            {
                "id": str(i),
                "asset_id": aid,
                "src_in": 2,
                "src_out": 12,
                "start": i * 10,
                "end": (i + 1) * 10,
                "audio": {"mute": False, "gain_milli": 1000},
            }
        )
    result = measure_timeline(
        manifest,
        analysis,
        {
            "project_id": "p",
            "workspace_id": "w",
            "sequence": seq,
            "captions": [],
            "music": None,
        },
    )
    assert result["repeated_source_frames"] == 10 and result["exact_duplicate_intervals"] == 1
    assert result["reference_asset_leakage"] == ["2"] and result["unverified_source_intervals"] == 1
    assert result["target_error_frames"] == 0 and result["median_shot_frames"] == 10
    assert result["original_coverage"] == 10 / 16
    assert result["beat_alignment_within_two_frames"] is None


def test_changes_are_snapshot_differences_not_operation_counts():
    before = {
        "workspace_id": "w",
        "project_id": "p",
        "revision": 2,
        "music": None,
        "captions": [],
        "sequence": [{"id": "s", "asset_id": "a", "src_in": 0, "src_out": 10, "audio": {"mute": False}}],
    }
    after = {**before, "revision": 3, "sequence": [{**before["sequence"][0], "src_out": 9, "audio": {"mute": True}}]}
    changes = compare(before, after)
    assert changes["trimmed_same_id"] == changes["source_audio_settings_changed"] == 1
    assert changes["operation_count"] is None
    with pytest.raises(ValueError, match="same project"):
        compare(before, {**after, "project_id": "different"})
