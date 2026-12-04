"""CP1-C black-box contract, concurrency, ownership and cross-runtime persistence."""

import json
import sqlite3
import subprocess
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from cutback.v2 import projects
from cutback.v2.api import create_app
from cutback.v2.store import initialize, pairing_code, register_asset, transaction
from cutback.v2.timeline import MediaRef, TimelineV1

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "contracts/timeline-v1"
BASE = "/api/v2/workspaces/w_demo/projects"


def fixture(name):
    return json.loads((CONTRACT / f"{name}.json").read_text())


def client(app):
    return TestClient(
        app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 51002), headers={"Origin": "http://127.0.0.1:8000"}
    )


def key(revision=None):
    headers = {"Idempotency-Key": str(uuid4())}
    if revision:
        headers["If-Match"] = f'"rev-{revision}"'
    return headers


@pytest.fixture
def local(tmp_path):
    path = tmp_path / "state" / "projects.db"
    app = create_app(path)
    with client(app) as c:
        code = pairing_code(path)
        session = c.post("/api/v2/session", json={"code": code})
        assert session.status_code == 200
        assert c.post("/api/v2/session", json={"code": code}).status_code == 401
        c.headers["X-CSRF-Token"] = session.json()["csrf_token"]
        yield path, c


@pytest.fixture
def project(local):
    path, c = local
    create_key = key()
    created = c.post(BASE, json={"name": "Manual"}, headers=create_key)
    assert created.status_code == 201
    assert c.post(BASE, json={"name": "Manual"}, headers=create_key).json() == created.json()
    p = created.json()["id"]
    url = f"{BASE}/{p}"
    initial = c.get(url + "/timeline").json()
    assert initial["sequence"] == [] and initial["revision"] == 1
    with pytest.raises(ValueError, match="empty"):
        TimelineV1.model_validate(initial).require_renderable()
    doc = fixture("golden")
    with transaction(path, write=True) as db:
        for a in doc["assets"]:
            storage = register_asset(db, "w_demo", p, MediaRef.model_validate(a))
            assert len(storage) == 32 and storage.isalnum()
    initial.update({k: doc[k] for k in ("assets", "sequence", "captions")})
    return path, c, url, initial


def test_contract_and_migration_roundtrip(tmp_path, monkeypatch):
    path = tmp_path / "project.db"
    # Feed the actual TS output to the ordinary SQLite append/read path.
    wire = json.loads(subprocess.check_output(["node", "frontend/scripts/check-timeline.mjs"], cwd=ROOT))
    assert wire == [fixture("golden"), fixture("modified")]
    assert fixture("schema") == {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **TimelineV1.model_json_schema(),
    }
    initialize(path)
    initialize(path)
    golden, modified = map(TimelineV1.model_validate, wire)
    with transaction(path, write=True) as db:
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert list(map(tuple, db.execute("SELECT * FROM migrations ORDER BY version"))) == [(1,), (2,), (3,)]
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO memberships VALUES('absent','local','owner')")
        db.execute("INSERT INTO projects VALUES('w_demo','p_fixture','Fixture',1)")
        from cutback.v2.timeline import empty_timeline

        initial = empty_timeline("w_demo", "p_fixture", golden.created_at)
        projects.append(db, initial, "local", "create")
        for a in golden.assets:
            register_asset(db, "w_demo", "p_fixture", a)
        for prev, target in [(initial, golden), (golden, modified)]:
            put = target.model_copy(deep=True, update={"revision": prev.revision, "updated_at": prev.updated_at})
            for s in put.sequence:
                old = next((s0 for s0 in prev.sequence if s0.id == s.id), None)
                if old:
                    s.provenance = old.provenance
            monkeypatch.setattr(projects, "stamp", lambda target=target: target.updated_at)
            assert projects.save(db, "w_demo", "p_fixture", "local", prev.revision, put) == target
    with transaction(path) as db:
        for expected in wire:
            assert projects.version(db, "w_demo", "p_fixture", expected["revision"]).model_dump() == expected
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute("UPDATE revisions SET document='{}'")


@pytest.mark.parametrize("case", fixture("invalid"), ids=lambda c: c["name"])
def test_invalid_fixture(project, case):
    _, c, url, doc = project
    target = doc
    for part in case["path"][:-1]:
        target = target[int(part)] if isinstance(target, list) else target[part]
    target[case["path"][-1]] = case["value"]
    assert c.put(url + "/timeline", json=doc, headers=key(1)).status_code == 422
    assert c.get(url).json()["head_revision"] == 1


def test_save_retry_history_restore_and_restart(project):
    path, c, url, doc = project
    assert c.put(url + "/timeline", headers=key(), json=doc).status_code == 428
    same = key(1)
    saved = c.put(url + "/timeline", headers=same, json=doc)
    assert saved.status_code == 200 and saved.headers["ETag"] == '"rev-2"'
    assert c.put(url + "/timeline", headers=key(1), json=doc).status_code == 412
    assert c.put(url + "/timeline", headers=key(2), json=saved.json()).json() == saved.json()
    changed = saved.json()
    changed["sequence"][1]["src_out"] -= 6
    changed["sequence"][1]["end"] -= 6
    assert c.put(url + "/timeline", headers=key(2), json=changed).json()["revision"] == 3
    replay = c.put(url + "/timeline", headers=same, json=doc)
    assert replay.json() == saved.json() and replay.headers["ETag"] == saved.headers["ETag"]
    assert c.put(url + "/timeline", headers=same, json=changed).status_code == 409
    with client(create_app(path)) as reopened:
        reopened.cookies.update(c.cookies)
        reopened.headers["X-CSRF-Token"] = c.headers["X-CSRF-Token"]
        assert reopened.get(url).json()["head_revision"] == 3
        assert reopened.get(url + "/versions/2").json() == saved.json()
        restore_key = key(3)
        restored = reopened.post(url + "/versions/2/restore", headers=restore_key)
        assert restored.status_code == 200 and restored.json()["revision"] == 4
        assert restored.json()["sequence"] == saved.json()["sequence"]
        assert reopened.post(url + "/versions/2/restore", headers=restore_key).json() == restored.json()
        assert [r["revision"] for r in reopened.get(url + "/versions").json()["items"]] == [1, 2, 3, 4]
        assert reopened.get(url + "/versions/2").json() == saved.json()


def test_concurrent_save(project):
    _, c, url, doc = project
    gate = Barrier(2)

    def write(text):
        payload = deepcopy(doc)
        payload["captions"][0]["text"] = text
        gate.wait(timeout=5)
        return c.put(url + "/timeline", headers=key(1), json=payload).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(write, ("one", "two"))) == [200, 412]
    assert len(c.get(url + "/versions").json()["items"]) == 2


def test_scoped_resources_and_replay(project):
    path, c, url, doc = project
    reuse = key(1)
    assert c.put(url + "/timeline", headers=reuse, json=doc).status_code == 200
    with transaction(path, write=True) as db:
        db.execute("INSERT INTO workspaces VALUES('w_other','Private')")
        db.execute("INSERT INTO users VALUES('other','Second operator')")
        db.execute("INSERT INTO memberships VALUES('w_other','other','owner')")
        foreign = projects.create(db, "w_other", "Private", "other")["id"]
        a = MediaRef.model_validate({**doc["assets"][0], "id": "other_asset"})
        register_asset(db, "w_other", foreign, a)
    assert c.get(BASE.replace("w_demo", "w_other") + "/" + foreign).status_code == 404
    assert c.get(BASE + "/" + foreign + "/versions/1").status_code == 404
    assert c.get("/api/v2/workspaces/w_demo/assets/other_asset").status_code == 404
    updated = c.get(url + "/timeline").json()
    updated["assets"].append(a.model_dump())
    assert c.put(url + "/timeline", json=updated, headers=key(2)).status_code == 404
    with transaction(path, write=True) as db:
        db.execute("DELETE FROM memberships WHERE user_id='local'")
    assert c.put(url + "/timeline", headers=reuse, json=doc).status_code == 404
    assert c.get(url + "/assets").status_code == 404


@pytest.mark.parametrize("what", ["metadata", "provenance", "brand", "caption-origin", "stamp", "lineage-header"])
def test_forged_claims(project, what):
    _, c, url, doc = project
    headers = key(1)
    if what == "metadata":
        doc["assets"][0]["frame_count"] += 30
    elif what == "provenance":
        doc["sequence"][0]["provenance"]["reason"] = "trusted evidence"
    elif what == "brand":
        doc["brand_profile_version_id"] = "unapproved"
    elif what == "caption-origin":
        doc["captions"][0]["origin"] = "gemini"
    elif what == "stamp":
        doc["created_at"] = "2026-11-28T00:00:00Z"
    else:
        headers["X-Draft-Job"] = "unverified"
    assert c.put(url + "/timeline", headers=headers, json=doc).status_code == 422


def test_media_lanes_and_limits():
    doc = fixture("golden")
    doc["assets"].append(
        dict(
            id="bed",
            kind="music",
            registry_version=1,
            label="Bed",
            frame_count=15,
            has_audio=True,
            width=None,
            height=None,
        )
    )
    doc["music"] = dict(asset_id="bed", src_in=14, mute=False, gain_milli=300)
    TimelineV1.model_validate(doc).require_renderable()
    doc["music"]["src_in"] = 15
    with pytest.raises(ValidationError, match="music"):
        TimelineV1.model_validate(doc)
    doc["music"] = None
    doc["captions"].append({**doc["captions"][0], "id": "another"})
    with pytest.raises(ValidationError, match="overlapping"):
        TimelineV1.model_validate(doc)
    doc["captions"] = []
    doc["assets"][1]["frame_count"] = 1000
    doc["sequence"][1].update(src_out=915, end=906)
    with pytest.raises(ValidationError, match="900"):
        TimelineV1.model_validate(doc)


def test_profile_and_session_boundaries(local):
    path, c = local
    for route in ("/", "/index.html", "/api/jobs/anything", "/api/demo", "/api/health", "/frontend/dist/index.html"):
        assert c.get(route).status_code == 404
    assert c.post("/api/jobs").status_code == 404
    assert c.post(BASE, headers={"X-CSRF-Token": "wrong"}, json={"name": "New"}).status_code == 403
    assert c.post(BASE, headers={"Origin": "http://other.invalid"}, json={"name": "New"}).status_code == 403
    assert c.get(BASE, headers={"Host": "other.invalid"}).status_code == 400
    assert c.delete("/api/v2/session").status_code == 204
    assert c.get(BASE).status_code == 401
    with TestClient(create_app(path), base_url="http://localhost", client=("192.0.2.1", 1234)) as remote:
        assert remote.get(BASE).status_code == 403


def test_failed_save_rolls_back_and_hold_same_project_boundary(project):
    path, c, url, doc = project
    # An asset with valid metadata in the same workspace is still scoped to its own project.
    with transaction(path, write=True) as db:
        sibling = projects.create(db, "w_demo", "Sibling", "local")["id"]
        a = MediaRef.model_validate({**doc["assets"][0], "id": "sibling_asset"})
        register_asset(db, "w_demo", sibling, a)
    doc["assets"].append(a.model_dump())
    attempt = key(1)
    assert c.put(url + "/timeline", headers=attempt, json=doc).status_code == 404
    assert c.get(url).json()["head_revision"] == 1
    with transaction(path) as db:
        assert not db.execute("SELECT 1 FROM requests WHERE key=?", (attempt["Idempotency-Key"],)).fetchone()
    doc["assets"].pop()
    assert c.put(url + "/timeline", headers=key(1), json=doc).status_code == 200
    assert c.post(url + "/versions/1/restore", headers=key(2), json={"revision": 99}).status_code == 422


def test_legacy_loopback_profile():
    from cutback.api import app

    with client(app) as legacy:
        assert legacy.get("/api/health").status_code == 200
        assert legacy.get(BASE).status_code == 404
    with TestClient(app, base_url="http://localhost", client=("192.0.2.1", 1234)) as remote:
        assert remote.get("/api/health").status_code == 403
