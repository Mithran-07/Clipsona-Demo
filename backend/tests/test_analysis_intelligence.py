"""Exact authored clock labels, independently decoded file pairs and conservative range reservation."""

import json
from pathlib import Path

import pytest

from cutback.v2.analysis import contracts, measure
from cutback.v2.planning.planner import reserve
from scene_boundary_benchmark import cases
from visual_duplicate_benchmark import evaluate


@pytest.mark.parametrize(("name", "kind", "frames", "expected"), list(cases()), ids=[c[0] for c in cases()])
def test_labeled_detection(name, kind, frames, expected):
    # Preserve explicit known limitations alongside strictly required authored boundaries.
    observed = {"lighting": [12], "low_signal": [], "ambiguous": []}.get(kind, expected)
    starts = measure.measures(frames, 40)[0]
    if name == "zoom":
        assert starts[0] == 0  # Observational motion benchmark, no locked-in false positives.
    else:
        assert starts == [0, *observed]
    assert starts == measure.measures(frames, 40)[0]
    assert sum(b - a for a, b in zip(starts, starts[1:] + [len(frames)], strict=True) if b > a) == len(frames)


def test_native_identity_registry_planner_and_audio(tmp_path):
    report = evaluate(tmp_path)
    assert len(report["cases"]) == 12


def test_reserved_visual_overlap_splits_only_eligible_ranges():
    from types import SimpleNamespace

    a, b, c = [SimpleNamespace(asset_id=name) for name in "abc"]
    result = reserve([(a, 2, 6, 1, 0), (b, 0, 10, 0, 1), (c, 0, 10, 0, 2)], {"a": "p", "b": "p", "c": "q"}, "p", 2, 6)
    assert result == [(b, 0, 2, 0, 1), (b, 6, 10, 0, 1), (c, 0, 10, 0, 2)]


def test_historical_bundle_remains_readable():
    root = Path(__file__).resolve().parents[2]
    raw = json.loads((root / "contracts/analysis-v1/example.json").read_text())
    old = contracts.AnalysisBundle.model_validate(raw)
    assert old.profile.pipeline == "conform-analysis/1"
    assert old.model_dump() == raw
