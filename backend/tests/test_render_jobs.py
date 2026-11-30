"""Exercise saved-revision render admission, publication, access and recovery."""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from test_platform_v2 import BASE, client, key

from cp1b_fixtures import generate
from cutback.v2 import projects, render_jobs, store
from cutback.v2.api import create_app
from cutback.v2.assets.service import Scope
from cutback.v2.timeline import manual_provenance


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("render-jobs") / "inputs")["a"]


@pytest.fixture
def active(tmp_path, source):
    database = tmp_path / "projects.sqlite"
    app = create_app(database)
    with client(app) as c:
        auth = c.post("/api/v2/session", json={"code": store.pairing_code(database)})
        assert auth.status_code == 200
        c.headers["X-CSRF-Token"] = auth.json()["csrf_token"]
        p = c.post(BASE, json={"name": "Render fixture"}, headers=key()).json()["id"]
        media = app.state.media
        with source.open("rb") as file:
            ref = media.ingest(Scope("local", "w_demo", p), file, "source.mp4", "video", rights_confirmed=True)
        project = f"{BASE}/{p}"
        initial = c.get(project + "/timeline").json()
        initial["assets"] = [ref.model_dump()]
        initial["sequence"] = [
            {
                "id": "clip",
                "asset_id": ref.id,
                "src_in": 1,
                "src_out": 7,
                "start": 0,
                "end": 6,
                "audio": {"mute": False, "gain_milli": 500},
                "provenance": manual_provenance("clip").model_dump(),
            }
        ]
        saved = c.put(project + "/timeline", json=initial, headers=key(1))
        assert saved.status_code == 200, saved.text
        yield c, app, database, project, saved.json()


def wait_status(c, url, desired):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        response = c.get(url)
        assert response.status_code == 200, response.text
        if response.json()["state"] in desired:
            return response.json()
        time.sleep(0.04)
    pytest.fail(f"expected {desired}, got {response.text}")


def submit(c, project, revision, headers=None):
    return c.post(project + "/renders", json={"revision": revision}, headers=headers or key())


def terminal(c, project, revision):
    response = submit(c, project, revision)
    assert response.status_code == 202, response.text
    return wait_status(c, project + "/renders/" + response.json()["id"], {"completed", "failed"})


def test_render_snapshot_replay_history_and_protected_ranges(active, monkeypatch):
    c, app, database, project, immutable = active
    jobs = app.state.render_jobs
    entered, release = threading.Event(), threading.Event()
    original = jobs._run_child
    calls = []

    def held(stage, descriptor):
        calls.append(stage)
        if len(calls) == 1:
            entered.set()
            assert release.wait(8)
        return original(stage, descriptor)

    monkeypatch.setattr(jobs, "_run_child", held)
    request_key = key()
    with ThreadPoolExecutor(max_workers=2) as pool:
        concurrent = [pool.submit(submit, c, project, 2, headers) for headers in (request_key, key())]
        rows = [r.result() for r in concurrent]
    ids = {r.json()["id"] for r in rows if r.status_code == 202}
    assert len(ids) == 1 and all(r.status_code == 202 for r in rows)
    job_id = ids.pop()
    job_url = f"{project}/renders/{job_id}"
    try:
        assert entered.wait(4)
        assert c.get(job_url + "/content").json()["error"]["code"] == "RENDER_NOT_READY"
        assert submit(c, project, 2, request_key).json()["id"] == job_id
        assert submit(c, project, 1, request_key).status_code == 409
        changed = c.get(project + "/timeline").json()
        changed["sequence"][0].update(src_in=7, src_out=12, end=5)
        newer = c.put(project + "/timeline", headers=key(2), json=changed)
        assert newer.status_code == 200 and newer.json()["revision"] == 3
        assert submit(c, project, 3).status_code == 429
    finally:
        release.set()
    old = wait_status(c, job_url, {"completed", "failed"})
    assert old["state"] == "completed", old
    assert old["revision"] == 2 and old["output"]["frames"] == 6
    assert old["timeline_digest"] == store.digest(store.canonical(immutable))
    assert len(calls) == 1 and submit(c, project, 2).json()["id"] == job_id
    url = old["content_url"]
    full = c.get(url)
    assert full.status_code == 200
    assert hashlib.sha256(full.content).hexdigest() == old["output"]["sha256"]
    assert full.headers["Cache-Control"] == "private, no-store"
    assert full.headers["Cross-Origin-Resource-Policy"] == "same-origin"
    partial = c.get(url, headers={"Range": "bytes=3-15"})
    assert partial.status_code == 206 and partial.content == full.content[3:16]
    assert partial.headers["Content-Range"] == f"bytes 3-15/{len(full.content)}"
    head = c.head(url + "?download=true", headers={"Range": "bytes=-10"})
    assert head.status_code == 206 and not head.content and head.headers["Content-Length"] == "10"
    assert head.headers["Content-Disposition"] == 'attachment; filename="clipsona-r2.mp4"'
    invalid = c.get(url, headers={"Range": "bytes=6-1"})
    assert invalid.status_code == 416 and invalid.headers["Content-Range"] == f"bytes */{len(full.content)}"
    assert c.get(url, headers={"Origin": "http://foreign.invalid"}).status_code == 403
    assert c.get(project + "/versions/2").json() == immutable
    fresh = terminal(c, project, 3)
    assert fresh["state"] == "completed" and fresh["output"]["frames"] == 5
    assert fresh["id"] != old["id"] and fresh["output"]["sha256"] != old["output"]["sha256"]
    first = c.get(project + "/renders?limit=1").json()
    second = c.get(project + "/renders?limit=1&cursor=" + first["next_cursor"]).json()
    assert first["items"] == [fresh] and second == {"items": [old], "next_cursor": None}
    public = json.dumps([old, fresh])
    assert str(database.parent) not in public and "manifest" not in public and "storage_key" not in public
    with client(create_app(database)) as reopened:
        reopened.cookies.update(c.cookies)
        assert reopened.get(job_url).json() == old
        assert reopened.get(url).content == full.content
        assert (
            reopened.delete("/api/v2/session", headers={"X-CSRF-Token": c.headers["X-CSRF-Token"]}).status_code == 204
        )
        assert reopened.get(url).status_code == 401
    assert c.get(url).status_code == 401


def test_render_rejects_untrusted_revision_access_and_missing_master(active):
    c, app, database, project, doc = active
    assert submit(c, project, 1).json()["error"]["code"] == "EMPTY_TIMELINE"
    assert submit(c, project, 3).status_code == 404
    invalid = c.post(project + "/renders", json={"revision": 2, "path": "/tmp/private.mp4"}, headers=key())
    assert invalid.status_code == 422
    assert c.post(project + "/renders", json={"revision": 2}).status_code == 422
    assert c.post(project + "/renders", content=b"{}", headers=key()).status_code == 415
    excessive = c.post(
        project + "/renders", content=iter([b" " * 3000] * 2), headers={**key(), "Content-Type": "application/json"}
    )
    assert excessive.status_code == 413
    assert submit(c, project, 2, {**key(), "X-CSRF-Token": "bad"}).status_code == 403
    assert submit(c, project, 2, {**key(), "Origin": "http://foreign.invalid"}).status_code == 403
    with client(app) as anonymous:
        assert submit(anonymous, project, 2).status_code == 401
    with store.transaction(database, write=True) as db:
        db.execute("INSERT INTO workspaces VALUES('foreign','Foreign')")
        other = projects.create(db, "foreign", "Other", "local")["id"]
    assert submit(c, f"/api/v2/workspaces/foreign/projects/{other}", 1).status_code == 404
    assert submit(c, f"{BASE}/{other}", 1).status_code == 404
    registered = doc["assets"][0]["id"]
    scope = Scope("local", "w_demo", doc["project_id"])
    asset = app.state.media.resolve(scope, registered, "normalized")
    asset.path.unlink()
    assert submit(c, project, 2).status_code == 409
    with store.transaction(database, write=True) as db:
        db.execute("UPDATE memberships SET role='viewer'")
    assert submit(c, project, 2).status_code == 403
    assert c.get(project + "/renders").json() == {"items": [], "next_cursor": None}


def test_publication_failure_and_retry_preserve_previous_export(active, monkeypatch):
    c, app, database, project, old_doc = active
    previous = terminal(c, project, 2)
    assert previous["state"] == "completed", previous
    changed = c.get(project + "/timeline").json()
    changed["sequence"][0]["audio"]["mute"] = True
    assert c.put(project + "/timeline", headers=key(2), json=changed).status_code == 200
    jobs = app.state.render_jobs
    original_sync = render_jobs.sync_directory

    def fail_after_rename(path):
        if path == jobs.root:
            raise OSError("simulated output publication failure")
        return original_sync(path)

    with monkeypatch.context() as fault:
        fault.setattr(render_jobs, "sync_directory", fail_after_rename)
        failed = terminal(c, project, 3)
    assert failed["state"] == "failed" and failed["error_code"] == "RENDER_PUBLICATION_FAILED"
    assert not jobs.artifact(failed["id"]).exists() and not jobs._stage(failed["id"]).exists()
    assert c.get(project + "/renders/" + failed["id"] + "/content").status_code == 409
    recovered = terminal(c, project, 3)
    assert recovered["state"] == "completed" and recovered["id"] != failed["id"]
    assert c.get(previous["content_url"]).status_code == 200
    assert c.get(project + "/versions/2").json() == old_doc
    with store.transaction(database) as db:
        assert not list(db.execute("PRAGMA foreign_key_check"))


def test_render_timeout_terminates_child_and_descendant(active, monkeypatch):
    c, app, _, project, _ = active
    jobs = app.state.render_jobs
    real_popen = subprocess.Popen
    spawned = app.state.render_jobs.root / "pids"
    command = (
        "import os,subprocess,sys,time; "
        "from pathlib import Path; "
        "p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(90)']); "
        "Path(sys.argv[1]).write_text(f'{os.getpid()} {p.pid}'); "
        "time.sleep(90)"
    )

    def launch(argv, **kwargs):
        if argv[:3] == [sys.executable, "-m", "cutback.v2.render_jobs"]:
            argv = [sys.executable, "-c", command, str(spawned)]
        return real_popen(argv, **kwargs)

    monkeypatch.setattr(render_jobs.subprocess, "Popen", launch)
    jobs.timeout = 0.5
    result = terminal(c, project, 2)
    assert result["state"] == "failed" and result["error_code"] == "RENDER_TIMEOUT"
    for pid in spawned.read_text().split():
        status = Path("/proc") / pid / "stat"
        try:
            assert status.read_text().split(") ", 1)[1].startswith("Z ")
        except FileNotFoundError:
            pass
    assert not jobs.artifact(result["id"]).exists()


def test_restart_reconciles_interrupted_work_and_preserves_revision(active):
    c, app, database, project, doc = active
    jobs = app.state.render_jobs
    # Simulate process loss after the rename and before SQLite publishes completion.
    jobs.stopping.set()
    jobs.wake.set()
    response = submit(c, project, 2)
    job_id = response.json()["id"]
    with store.transaction(database, write=True) as db:
        db.execute("UPDATE render_jobs SET state='running',started_at=? WHERE id=?", (store.stamp(), job_id))
    jobs._stage(job_id).mkdir()
    jobs.artifact(job_id).write_bytes(b"incomplete")
    unknown = jobs.root / "operator-file"
    unknown.write_text("keep")
    # A new app instance acquires the released worker lock before recovering.
    with client(create_app(database)) as reopened:
        reopened.cookies.update(c.cookies)
        reopened.headers["X-CSRF-Token"] = c.headers["X-CSRF-Token"]
        result = wait_status(reopened, project + "/renders/" + job_id, {"failed"})
        assert result["error_code"] == "RENDER_INTERRUPTED"
        assert reopened.get(project + "/renders/" + job_id + "/content").status_code == 409
        assert reopened.get(project + "/timeline").json() == doc
        assert terminal(reopened, project, 2)["state"] == "completed"
    assert not jobs.artifact(job_id).exists() and not jobs._stage(job_id).exists()
    assert unknown.read_text() == "keep"


def test_migration_adds_render_jobs_to_an_existing_v1_database(tmp_path):
    database = tmp_path / "v1.sqlite"
    with store.transaction(database, write=True) as db:
        db.execute("CREATE TABLE migrations(version INTEGER PRIMARY KEY)")
        store.apply_migration(db, 1)
        db.execute("INSERT INTO users VALUES('local','Old local operator')")
        db.execute("INSERT INTO workspaces VALUES('w_demo','Existing workspace')")
        db.execute("INSERT INTO memberships VALUES('w_demo','local','owner')")
        project = projects.create(db, "w_demo", "Saved project", "local")
        saved = projects.version(db, "w_demo", project["id"], 1)
    store.initialize(database)
    store.initialize(database)
    with store.transaction(database) as db:
        assert projects.version(db, "w_demo", project["id"], 1) == saved
        assert db.execute("SELECT count(*) FROM render_jobs").fetchone()[0] == 0
        assert [r[0] for r in db.execute("SELECT version FROM migrations ORDER BY version")] == [1, 2, 3]


def test_worker_continues_after_database_busy(active, monkeypatch):
    c, app, _, project, _ = active
    jobs = app.state.render_jobs
    original = jobs._work_once
    raised = threading.Event()

    def once(descriptor):
        if not raised.is_set():
            raised.set()
            raise sqlite3.OperationalError("simulated database lock timeout")
        return original(descriptor)

    monkeypatch.setattr(jobs, "_work_once", once)
    assert terminal(c, project, 2)["state"] == "completed"
    assert raised.is_set()


def test_running_child_terminates_when_supervisor_exits(active):
    c, app, database, project, _ = active
    jobs = app.state.render_jobs
    jobs.stopping.set()
    jobs.wake.set()
    queued = submit(c, project, 2)
    assert queued.status_code == 202 and queued.json()["state"] == "queued"
    job_id = queued.json()["id"]
    started = jobs.root / "worker-test-pids"
    backend = Path(render_jobs.__file__).resolve().parents[2]
    # Use a real supervisor and parent watcher with a controllably long render subprocess.
    # This exercises the inherited worker lock without taking the browser's HTTP ports.
    supervisor_code = """
import os, sys, subprocess
from pathlib import Path
from cutback.v2 import render_jobs

payload = '''
import os, subprocess, sys, threading, time
from pathlib import Path
from cutback.v2.render_jobs import _watch_parent
threading.Thread(target=_watch_parent, args=(os.getppid(),), daemon=True).start()
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(90)"])
Path(sys.argv[1]).write_text(f"{os.getpid()} {child.pid}")
time.sleep(90)
'''
launch = subprocess.Popen
def gated(args, **kwargs):
    if args[:3] == [sys.executable, "-m", "cutback.v2.render_jobs"]:
        return launch([sys.executable, "-c", payload, sys.argv[2]], **kwargs)
    return launch(args, **kwargs)
render_jobs.subprocess.Popen = gated
render_jobs.RenderJobs(Path(sys.argv[1]))._serve()
"""
    with subprocess.Popen(
        [sys.executable, "-c", supervisor_code, str(database), str(started)],
        env={**os.environ, "PYTHONPATH": str(backend)},
    ) as supervisor:
        try:
            deadline = time.monotonic() + 6
            while not started.exists() and time.monotonic() < deadline and supervisor.poll() is None:
                time.sleep(0.05)
            assert started.exists()
            assert c.get(f"{project}/renders/{job_id}").json()["state"] == "running"
        finally:
            supervisor.kill()
    with client(create_app(database)) as reopened:
        reopened.cookies.update(c.cookies)
        recovered = wait_status(reopened, f"{project}/renders/{job_id}", {"failed"})
        assert recovered["error_code"] == "RENDER_INTERRUPTED"
    for pid in started.read_text().split():
        status = Path("/proc") / pid / "stat"
        try:
            assert status.read_text().split(") ", 1)[1].startswith("Z ")
        except FileNotFoundError:
            pass
    assert not jobs.artifact(job_id).exists() and not jobs._stage(job_id).exists()
