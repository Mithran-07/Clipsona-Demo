"""Persistent render jobs with private staging and one worker per V2 database."""

import fcntl
import json
import logging
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.concurrency import run_in_threadpool

from . import rendering, store
from .assets.service import sync_directory
from .projects import Problem

log = logging.getLogger(__name__)
OUTPUT_CAP = rendering.OUTPUT_CAP
RETENTION_CAP = 8 * 1024**3
JOB_CAP = 2048
RENDER_TIMEOUT = 180.0
ID = re.compile(r"[0-9a-f]{32}")
CODE = re.compile(r"[A-Z][A-Z_0-9]{0,63}")


def _kill(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


class RenderJobs:
    def __init__(self, database: Path):
        self.database = database
        self.root = database.with_name(database.name + ".renders")
        self.root.mkdir(mode=0o700, exist_ok=True)
        self.stopping = threading.Event()
        self.wake = threading.Event()
        self.timeout = RENDER_TIMEOUT

    def artifact(self, job_id):
        if not ID.fullmatch(job_id):
            raise Problem(404, "RENDER_NOT_FOUND")
        return self.root / (job_id + ".mp4")

    def _stage(self, job_id):
        if not ID.fullmatch(job_id):
            raise ValueError("invalid internal render ID")
        return self.root / (".stage-" + job_id)

    def discard_partial(self, job_id):
        stage = self._stage(job_id)
        if stage.is_dir() and not stage.is_symlink():
            shutil.rmtree(stage)
        self.artifact(job_id).unlink(missing_ok=True)

    def get(self, db, w, p, job_id):
        row = db.execute(
            "SELECT * FROM render_jobs WHERE workspace_id=? AND project_id=? AND id=?",
            (w, p, job_id),
        ).fetchone()
        if row is None:
            raise Problem(404, "RENDER_NOT_FOUND")
        return row

    def receipt(self, db, identity, fingerprint):
        row = db.execute(
            "SELECT digest,result FROM requests WHERE workspace_id=? AND actor=? AND operation=? AND key=?",
            identity,
        ).fetchone()
        if row and row["digest"] != fingerprint:
            raise Problem(409, "KEY_REUSED")
        return json.loads(row["result"]) if row else None

    def admit(self, db, w, p, actor, manifest, identity, fingerprint):
        replay = self.receipt(db, identity, fingerprint)
        if replay:
            return self.get(db, w, p, replay)
        duplicates = db.execute(
            "SELECT * FROM render_jobs WHERE workspace_id=? AND project_id=? AND snapshot_digest=? "
            "AND state IN ('queued','running','completed') ORDER BY created_at DESC",
            (w, p, manifest.snapshot_digest),
        )
        row = next((r for r in duplicates if r["state"] != "completed" or self.artifact(r["id"]).is_file()), None)
        if row:
            job_id = row["id"]
        else:
            if db.execute("SELECT 1 FROM render_jobs WHERE state IN ('queued','running')").fetchone():
                raise Problem(429, "RENDER_WORKER_BUSY")
            count, used = db.execute(
                "SELECT count(*),coalesce(sum(json_extract(output,'$.size_bytes')),0) FROM render_jobs"
            ).fetchone()
            if count >= JOB_CAP or used + OUTPUT_CAP > RETENTION_CAP:
                raise Problem(413, "RENDER_STORAGE_LIMIT")
            job_id = manifest.job_id
            db.execute(
                "INSERT INTO render_jobs(id,workspace_id,project_id,revision,actor_id,timeline_digest,snapshot_digest,"
                "manifest,state,created_at) VALUES(?,?,?,?,?,?,?,?,'queued',?)",
                (
                    job_id,
                    w,
                    p,
                    manifest.timeline.revision,
                    actor,
                    manifest.timeline_digest,
                    manifest.snapshot_digest,
                    manifest.model_dump_json(),
                    store.stamp(),
                ),
            )
        db.execute("INSERT INTO requests VALUES(?,?,?,?,?,?)", (*identity, fingerprint, json.dumps(job_id)))
        return self.get(db, w, p, job_id)

    @asynccontextmanager
    async def lifespan(self, app):
        self.stopping.clear()
        worker = threading.Thread(target=self._serve, name="v2-render-worker", daemon=True)
        worker.start()
        try:
            yield
        finally:
            self.stopping.set()
            self.wake.set()
            await run_in_threadpool(worker.join)

    def _serve(self):
        while not self.stopping.is_set():
            try:
                with (self.root / "worker.lock").open("ab") as lock:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        pass
                    else:
                        self._work_once(lock.fileno())
            except (OSError, RuntimeError, ValueError, sqlite3.DatabaseError):
                log.exception("Render worker iteration failed")
            self.wake.wait(0.25)
            self.wake.clear()

    def _failed(self, job_id, code):
        with store.transaction(self.database) as db:
            row = db.execute("SELECT state FROM render_jobs WHERE id=?", (job_id,)).fetchone()
        if row is None or row["state"] != "running":
            return
        self.discard_partial(job_id)
        with store.transaction(self.database, write=True) as db:
            db.execute(
                "UPDATE render_jobs SET state='failed',error_code=?,finished_at=? WHERE id=? AND state='running'",
                (code, store.stamp(), job_id),
            )

    def _work_once(self, descriptor):
        with store.transaction(self.database) as db:
            running = db.execute("SELECT id FROM render_jobs WHERE state='running'").fetchone()
            row = db.execute("SELECT id,manifest FROM render_jobs WHERE state='queued'").fetchone()
        # A live worker and any child rendering process hold the same filesystem lock.
        if running:
            self._failed(running["id"], "RENDER_INTERRUPTED")
        if not row or self.stopping.is_set():
            return
        job_id = row["id"]
        with store.transaction(self.database, write=True) as db:
            db.execute("UPDATE render_jobs SET state='running',started_at=? WHERE id=?", (store.stamp(), job_id))
        stage = self._stage(job_id)
        try:
            stage.mkdir(mode=0o700)
            (stage / "manifest.json").write_text(row["manifest"])
            output = self._run_child(stage, descriptor)
            self._publish(job_id, stage, output)
        except Problem as e:
            self._failed(job_id, e.code)
        except Exception:
            log.exception("Could not complete render %s", job_id)
            # The row check preserves already committed artifacts after ambiguous I/O failures.
            self._failed(job_id, "RENDER_PUBLICATION_FAILED")
        finally:
            if stage.exists():
                shutil.rmtree(stage)

    def _run_child(self, stage, descriptor):
        pythonpath = os.pathsep.join(
            p for p in (str(Path(__file__).resolve().parents[2]), os.getenv("PYTHONPATH")) if p
        )
        with subprocess.Popen(
            [sys.executable, "-m", "cutback.v2.render_jobs", str(stage), str(os.getpid()), str(self.timeout)],
            env={**os.environ, "PYTHONPATH": pythonpath},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            pass_fds=(descriptor,),
        ) as child:
            deadline = time.monotonic() + self.timeout
            try:
                while child.poll() is None:
                    if self.stopping.wait(0.05):
                        raise Problem(503, "RENDER_INTERRUPTED")
                    if time.monotonic() >= deadline:
                        raise Problem(503, "RENDER_TIMEOUT")
                if child.returncode:
                    raise Problem(500, "RENDER_PROCESS_FAILED")
            except BaseException:
                _kill(child)
                raise
        result = json.loads((stage / "worker-result.json").read_text())
        if "error_code" in result:
            code = result["error_code"]
            raise Problem(500, code if CODE.fullmatch(code) else "RENDER_PROCESS_FAILED")
        return result

    def _publish(self, job_id, stage, output):
        rendered = stage / "output.mp4"
        if not rendered.is_file() or not 0 < rendered.stat().st_size <= OUTPUT_CAP:
            raise Problem(500, "RENDER_OUTPUT_UNAVAILABLE")
        if output["size_bytes"] != rendered.stat().st_size:
            raise Problem(500, "RENDER_OUTPUT_MISMATCH")
        artifact = self.artifact(job_id)
        if artifact.exists():
            raise Problem(500, "RENDER_OUTPUT_COLLISION")
        with rendered.open("rb") as content:
            os.fsync(content.fileno())
        rendered.rename(artifact)
        sync_directory(stage)
        sync_directory(self.root)
        with store.transaction(self.database, write=True) as db:
            result = db.execute(
                "UPDATE render_jobs SET state='completed',output=?,finished_at=? WHERE id=? AND state='running'",
                (store.canonical(output), store.stamp(), job_id),
            )
            if result.rowcount != 1:
                raise RuntimeError("render publication lost its job")


def _watch_parent(pid):
    # The server can die mid-encode. Kill only this isolated subprocess group.
    while os.getppid() == pid:
        time.sleep(0.2)
    os.killpg(os.getpgrp(), signal.SIGKILL)


def _child(stage: Path, parent: int, timeout: float):
    threading.Thread(target=_watch_parent, args=(parent,), daemon=True).start()
    manifest = rendering.RenderManifest.model_validate_json((stage / "manifest.json").read_text())
    try:
        result = rendering.render(manifest, stage, timeout=timeout)
    except Problem as e:
        result = {"error_code": e.code}
    (stage / "worker-result.json").write_text(store.canonical(result))


if __name__ == "__main__":
    _child(Path(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3]))
