import json

from cutback.config import SAMPLES_DIR
from cutback.schemas import ClipInfo, EditPlan, StyleProfile


def test_samples_match_contracts():
    StyleProfile.model_validate(json.loads((SAMPLES_DIR / "style_profile.json").read_text()))
    for c in json.loads((SAMPLES_DIR / "clip_analysis.json").read_text()):
        ClipInfo.model_validate(c)
    plan = EditPlan.model_validate(json.loads((SAMPLES_DIR / "edit_plan.json").read_text()))
    assert plan.segments and plan.segments[0].reason


def test_edit_plan_keeps_original_field_names():
    data = json.loads((SAMPLES_DIR / "edit_plan.json").read_text())
    seg = data["segments"][0]
    for key in ("order", "clip", "in", "out", "on_beat", "reason"):
        assert key in seg
    assert {"avg_shot_sec", "cuts_on_beat_pct"} <= set(data["style_match"])
    assert "pass" in data["style_match"]["checks"][0]
