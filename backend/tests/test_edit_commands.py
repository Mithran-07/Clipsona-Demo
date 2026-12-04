import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from cutback.v2.edit_commands import evaluate
from cutback.v2.edit_contract import EditTransaction
from cutback.v2.edit_diff import diff
from cutback.v2.projects import Problem
from cutback.v2.timeline import MediaRef, TimelineV1

CONTRACT = Path(__file__).resolve().parents[2] / "contracts/edit-commands-v1"
DATA = json.loads((CONTRACT / "cases.json").read_text())
ASSETS = {a["id"]: MediaRef.model_validate(a) for a in DATA["registry"]}


def timeline(name):
    state = DATA["states"][name]
    return TimelineV1.model_validate({**DATA["envelope"], **state, "assets": [ASSETS[i] for i in state["assets"]]})


def test_wire_schema():
    assert json.loads((CONTRACT / "schema.json").read_text()) == {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **EditTransaction.model_json_schema(),
    }


@pytest.mark.parametrize("case", DATA["cases"], ids=lambda c: c["name"])
def test_shared(case):
    base = timeline(case["initial"])

    def execute():
        tx = EditTransaction(
            contract_version=1,
            operation_id="op",
            base_revision=1,
            commands=case["commands"],
            selection=case.get("selection"),
        )
        return evaluate(base, tx, ASSETS)

    if case["expected"] is None:
        with pytest.raises((ValidationError, Problem)):
            execute()
    else:
        after = execute()
        assert after == timeline(case["expected"])
        changes = diff(base, after)
        ids = set().union(
            *(
                changes[k]
                for k in ("added_clips", "removed_clips", "source_ranges", "positions", "captions", "clip_audio")
            )
        )
        if changes["music"]:
            ids.add("music")
        assert sorted(ids) == case["affected"]
    assert base == timeline(case["initial"])


def test_all_interior_splits_and_rejoins_cover_same_source_frames():
    base = timeline("two")
    for frame in range(1, 10):
        segment = next((s for s in base.sequence if s.start < frame < s.end), None)
        if segment is None:
            continue
        packet = EditTransaction(
            contract_version=1,
            base_revision=1,
            operation_id="split",
            commands=[dict(type="SplitClip", id=segment.id, frame=frame, new_id="new")],
        )
        result = evaluate(base, packet, ASSETS)

        def samples(doc):
            return [(s.asset_id, f, s.audio) for s in doc.sequence for f in range(s.src_in, s.src_out)]

        assert samples(base) == samples(result)
