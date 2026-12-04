from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from test_platform_v2 import client, key

from cutback.v2 import projects, store
from cutback.v2.api import create_app
from cutback.v2.assets.service import Scope
from cutback.v2.edit_transactions import synthetic_first_cut
from cutback.v2.timeline import MediaRef

pytest_plugins = ["test_platform_v2"]

ADD = dict(type="AddClip", id="left", at=0, asset_id="asset_1", src_in=0, src_out=6)
SPLIT = dict(type="SplitClip", id="left", frame=4, new_id="right")


def packet(*commands, base=1, **extra):
    return dict(contract_version=1, operation_id="edit", base_revision=base, commands=list(commands), **extra)


def test_preview_approval_replay_restore_and_restart(project):
    path, c, url, _ = project
    headers = key(1)
    initial = c.get(url + "/timeline").json()
    body = packet(ADD, SPLIT)
    preview = c.post(url + "/commands/preview", json=body, headers=headers)
    assert preview.status_code == 200 and preview.headers["ETag"] == '"rev-1"'
    proposed = preview.json()
    assert proposed["diff"]["added_clips"] == ["left", "right"]
    assert proposed["diff"]["duration"] == {"before": 0, "after": 6}
    assert not proposed["diff"]["positions"] and proposed["diff"]["reorder"] is None
    assert c.get(url + "/timeline").json() == initial
    with store.transaction(path) as db:
        assert db.execute("SELECT count(*) FROM revisions").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM requests").fetchone()[0] == 1  # creation only
    body["proposal_ref"] = proposed["proposal_ref"]
    assert c.post(url + "/commands/commit", json=body, headers=key(1)).status_code == 422
    changed = {**body, "commands": [ADD]}
    assert c.post(url + "/commands/commit", json=changed, headers=headers).status_code == 422
    accepted = c.post(url + "/commands/commit", json=body, headers=headers)
    assert accepted.status_code == 200 and accepted.headers["ETag"] == '"rev-2"'
    doc = accepted.json()
    assert doc == {**proposed["timeline"], "revision": 2, "updated_at": doc["updated_at"]}
    undo = c.post(url + "/versions/1/restore", headers=key(2))
    assert undo.json()["sequence"] == [] and undo.json()["revision"] == 3
    assert c.post(url + "/versions/2/restore", headers=key(2)).status_code == 412
    with client(create_app(path)) as reopened:
        reopened.cookies.update(c.cookies)
        reopened.headers["X-CSRF-Token"] = c.headers["X-CSRF-Token"]
        # A client that lost the commit response recovers the original receipt after restart.
        replay = reopened.post(url + "/commands/commit", json=body, headers=headers)
        assert replay.json() == doc and replay.headers["ETag"] == '"rev-2"'
        assert reopened.get(url + "/timeline").json()["revision"] == 3
        assert reopened.post(url + "/commands/commit", json=changed, headers=headers).status_code == 409
        redo = reopened.post(url + "/versions/2/restore", headers=key(3))
        assert redo.json()["sequence"] == doc["sequence"] and redo.json()["revision"] == 4
        assert reopened.get(url + "/versions/2").json() == doc


@pytest.mark.parametrize("mode", ["commit", "preview"])
def test_rollback_and_intake(project, mode):
    path, c, url, _ = project
    endpoint = url + "/commands/" + mode
    headers = key(1)
    for commands, code in [
        ([ADD, {**SPLIT, "frame": 6}], "INVALID_SPLIT_FRAME"),
        ([ADD, {**SPLIT, "new_id": "left"}], "INVALID_COMMAND_RESULT"),
        ([ADD, {**SPLIT, "origin": "mock"}], "INVALID_TRANSACTION"),
    ]:
        response = c.post(endpoint, json=packet(*commands), headers=headers)
        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == code and error["fields"]["command_index"] == 1
    for extra in [
        {"commands": []},
        {"commands": [ADD] * 65},
        {"contract_version": True},
        {"actor": "other"},
        {"workspace_id": "other"},
        {"project_id": "other"},
        {"origin": "gemini"},
        {"proposal_ref": "nonexistent"},
    ]:
        assert c.post(endpoint, json={**packet(ADD), **extra}, headers=headers).status_code == 422
    assert c.post(endpoint, json=packet(ADD), headers={**headers, "X-Draft-Job": "fake"}).status_code == 422
    assert c.post(endpoint, json=packet(ADD), headers=key()).status_code == 428
    assert c.post(endpoint, json=packet(ADD), headers={"If-Match": '"rev-1"'}).status_code == 422
    assert c.post(endpoint, json=packet(ADD, base=2), headers=headers).status_code == 412
    assert c.post(endpoint, json=packet(ADD), headers={**headers, "If-Match": 'W/"rev-1"'}).status_code == 412
    assert c.post(endpoint, content=b"x", headers=headers).status_code == 415
    assert c.post(endpoint, json={"text": "x" * 65536}, headers=headers).status_code == 413
    assert c.get(url).json()["head_revision"] == 1
    with store.transaction(path) as db:
        assert db.execute("SELECT count(*) FROM requests").fetchone()[0] == 1


def test_stale_approval_and_isolation(project):
    path, c, url, manual = project
    h = key(1)
    body = packet(ADD)
    ref = c.post(url + "/commands/preview", json=body, headers=h).json()["proposal_ref"]
    assert c.put(url + "/timeline", json=manual, headers=key(1)).status_code == 200
    assert c.post(url + "/commands/commit", json={**body, "proposal_ref": ref}, headers=h).status_code == 412
    with store.transaction(path, write=True) as db:
        foreign = projects.create(db, "w_demo", "Other", "local")["id"]
        store.register_asset(db, "w_demo", foreign, MediaRef.model_validate({**manual["assets"][0], "id": "foreign"}))
        db.execute("INSERT INTO workspaces VALUES('other','Other')")
        hidden = projects.create(db, "other", "Hidden", "local")["id"]
    for action in ("preview", "commit"):
        endpoint = url + "/commands/" + action
        assert c.post(endpoint, json=packet({**ADD, "asset_id": "foreign"}, base=2), headers=key(2)).status_code == 404
        for bad in [endpoint.replace("w_demo", "other"), endpoint.replace(url.split("/")[-1], hidden)]:
            assert c.post(bad, json=body, headers=h).status_code == 404
        assert c.post(endpoint, json=body, headers={**h, "X-CSRF-Token": "invalid"}).status_code == 403
    fresh = packet({**ADD, "id": "extra"}, base=2)
    h = key(2)
    assert c.post(url + "/commands/commit", json=fresh, headers=h).status_code == 200
    with store.transaction(path, write=True) as db:
        db.execute("UPDATE memberships SET role='viewer' WHERE user_id='local'")
    assert c.post(url + "/commands/commit", json=fresh, headers=h).status_code == 403
    assert c.post(url + "/commands/preview", json=fresh, headers=h).status_code == 403
    with store.transaction(path, write=True) as db:
        db.execute("DELETE FROM sessions")
    assert c.post(url + "/commands/commit", json=fresh, headers=h).status_code == 401


@pytest.mark.parametrize("other", ["command", "document", "exact_retry"])
def test_competing_writers(project, other):
    _, c, url, doc = project
    h = key(1)
    gate = Barrier(2)

    def write(i):
        gate.wait(timeout=5)
        if i and other == "document":
            return c.put(url + "/timeline", json=doc, headers=key(1))
        return c.post(
            url + "/commands/commit", json=packet(ADD), headers=h if not i or other == "exact_retry" else key(1)
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(write, range(2)))
    assert sorted(r.status_code for r in responses) == ([200, 200] if other == "exact_retry" else [200, 412])
    if other == "exact_retry":
        assert responses[0].json() == responses[1].json()
    assert len(c.get(url + "/versions").json()["items"]) == 2


def test_generated_initialization_and_preserve_human_edits(project):
    path, c, url, _ = project
    scope = Scope("local", "w_demo", url.split("/")[-1])
    body = packet(ADD)
    ident = str(uuid4())

    def publish(payload):
        return synthetic_first_cut(path, scope, payload, ident)

    with pytest.raises(projects.Problem, match="ASSET_NOT_FOUND"):
        publish(packet({**ADD, "asset_id": "imaginary"}))
    with pytest.raises(projects.Problem, match="DUPLICATE_ID"):
        publish(packet(ADD, ADD))
    with pytest.raises(projects.Problem, match="NOT_FOUND"):
        synthetic_first_cut(path, Scope("other", "w_demo", scope.project), body, ident)
    result = publish(body)
    generated = result["sequence"][0]
    assert generated["id"] != ADD["id"] and generated["provenance"]["origin"] == "deterministic"
    assert generated["provenance"]["evidence_ids"] == [ADD["asset_id"]]
    assert generated["provenance"]["decision_id"] == generated["id"]
    trim = packet(dict(type="TrimClip", id=generated["id"], src_in=1, src_out=5), base=2)
    edit = c.post(url + "/commands/commit", json=trim, headers=key(2)).json()
    assert edit["sequence"][0]["provenance"] == {**generated["provenance"], "modified_fields": ["src_in", "src_out"]}
    assert publish(body) == result
    with pytest.raises(projects.Problem, match="KEY_REUSED"):
        publish(packet({**ADD, "src_out": 3}))
    with pytest.raises(projects.Problem, match="PRISTINE_PROJECT_REQUIRED"):
        synthetic_first_cut(path, scope, packet(ADD, base=3), str(uuid4()))
    assert c.get(url + "/timeline").json() == edit


def test_allocations_survive_rollback_and_authorization_precedes_replay(project, monkeypatch):
    path, c, url, _ = project
    scope = Scope("local", "w_demo", url.split("/")[-1])
    ident = str(uuid4())
    body = packet(
        ADD,
        dict(type="AddCaption", id="caption", text="x", start=0, end=1, x=500, y=700, size_px=24, font_id="demo-bold"),
    )
    observed = {}
    append = projects.append

    def interrupted(db, doc, actor, source):
        append(db, doc, actor, source)
        observed.update(doc.model_dump())
        raise RuntimeError("publication interrupted")

    with monkeypatch.context() as m:
        m.setattr(projects, "append", interrupted)
        with pytest.raises(RuntimeError, match="interrupted"):
            synthetic_first_cut(path, scope, body, ident)
    assert c.get(url).json()["head_revision"] == 1
    result = synthetic_first_cut(path, scope, body, ident)
    assert result["sequence"] == observed["sequence"] and result["captions"] == observed["captions"]
    assert result["captions"][0]["origin"] == "deterministic"
    assert result["captions"][0]["id"] != "caption"
    with store.transaction(path, write=True) as db:
        db.execute("DELETE FROM memberships")
    with pytest.raises(projects.Problem, match="NOT_FOUND"):
        synthetic_first_cut(path, scope, body, ident)


def test_scoped_diff_preview_and_noop_publication(project):
    _, c, url, manual = project
    base = c.put(url + "/timeline", json=manual, headers=key(1)).json()
    assert base["revision"] == 2
    h = key(2)
    trim = packet(
        dict(type="TrimClip", id="seg_1", src_in=1, src_out=6), base=2, selection={"kind": "clip", "id": "seg_1"}
    )
    result = c.post(url + "/commands/preview", json=trim, headers=h).json()
    delta = result["diff"]
    assert sorted(delta["positions"]) == ["seg_1", "seg_2"]
    assert list(delta["source_ranges"]) == ["seg_1"]
    assert delta["reorder"] is None and delta["clip_audio"] == {} and delta["captions"] == {} and delta["music"] is None
    proposed = result["timeline"]["sequence"][1]
    assert {**proposed, "start": 6, "end": 36} == base["sequence"][1]
    redo_order = packet(dict(type="ReorderClip", id="seg_2", to=0), base=2)
    delta = c.post(url + "/commands/preview", json=redo_order, headers=h).json()["diff"]
    assert delta["reorder"] == {"before": ["seg_1", "seg_2"], "after": ["seg_2", "seg_1"]}
    assert delta["source_ranges"] == {}
    noop = packet(dict(type="SetClipMute", id="seg_1", mute=False), base=2)
    assert c.post(url + "/commands/commit", json=noop, headers=h).json() == base
    assert c.get(url).json()["head_revision"] == 2
