"""One supervised, deadline-limited analysis process per private SQLite database."""

import fcntl
import logging
import os
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.concurrency import run_in_threadpool

from .. import store
from ..assets.service import Scope, authorize
from ..projects import Problem
from .contracts import Selection

MAX_JOBS = 128
MAX_BUNDLE = 2 * 1024 * 1024
TIMEOUT = 120
log = logging.getLogger(__name__)


def failed(path, job, code):
    with store.transaction(path, write=True) as db:
        db.execute(
            "UPDATE analysis_jobs SET state='failed',stage='failed',error_code=?,finished_at=? WHERE id=? AND state='running'",
            (code, store.stamp(), job),
        )


def execute(path, job):
    from .pipeline import analyze

    with store.transaction(path) as db:
        row = db.execute("SELECT * FROM analysis_jobs WHERE id=? AND state='running'", (job,)).fetchone()
    scope = Scope(row["actor"], row["workspace_id"], row["project_id"])

    def stage(name):
        with store.transaction(path, write=True) as db:
            db.execute("UPDATE analysis_jobs SET stage=? WHERE id=?", (name, job))

    try:
        result = analyze(path, scope, Selection.model_validate_json(row["inputs"]), row["cache_key"], stage)
        data = result.model_dump_json()
        if len(data.encode()) > MAX_BUNDLE:
            raise Problem(413, "ANALYSIS_RESULT_LIMIT")
        with store.transaction(path, write=True) as db:
            authorize(db, scope, write=True)
            db.execute(
                "UPDATE analysis_jobs SET state='completed',stage='completed',finished_at=?,bundle=? WHERE id=? AND state='running'",
                (store.stamp(), data, job),
            )
    except Problem as exc:
        failed(path, job, exc.code)


class AnalysisJobs:
    def __init__(self, path):
        self.path = path
        self.stop = threading.Event()
        self.wake = threading.Event()

    @asynccontextmanager
    async def lifespan(self):
        self.stop.clear()
        thread = threading.Thread(target=self.serve, name="analysis-worker", daemon=True)
        thread.start()
        try:
            yield
        finally:
            self.stop.set()
            self.wake.set()
            await run_in_threadpool(thread.join)

    def serve(self):
        while not self.stop.is_set():
            try:
                with self.path.with_suffix(".analysis.lock").open("ab") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    self.iteration(lock.fileno())
            except BlockingIOError:
                pass
            except (OSError, sqlite3.Error):
                log.exception("Analysis worker unavailable")
            self.wake.wait(0.4)
            self.wake.clear()

    def iteration(self, fd):
        with store.transaction(self.path) as db:
            row = db.execute(
                "SELECT id,state FROM analysis_jobs WHERE state IN ('queued','running') ORDER BY created_at LIMIT 1"
            ).fetchone()
        if not row:
            return
        job = row["id"]
        if row["state"] == "running":
            failed(self.path, job, "ANALYSIS_INTERRUPTED")
            return
        with store.transaction(self.path, write=True) as db:
            db.execute(
                "UPDATE analysis_jobs SET state='running',stage='validation',started_at=? WHERE id=?",
                (store.stamp(), job),
            )
        env = {
            **os.environ,
            "PYTHONPATH": str(Path(__file__).resolve().parents[3]),
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
        }
        start = time.monotonic()
        with subprocess.Popen(
            [sys.executable, "-m", "cutback.v2.analysis.jobs", str(self.path), job],
            env=env,
            pass_fds=(fd,),
            start_new_session=True,
        ) as child:
            while child.poll() is None:
                if self.stop.wait(0.05) or time.monotonic() - start > TIMEOUT:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    failed(self.path, job, "ANALYSIS_INTERRUPTED" if self.stop.is_set() else "ANALYSIS_TIMEOUT")
                    return
            if child.returncode:
                failed(self.path, job, "ANALYSIS_PROCESS_FAILED")


if __name__ == "__main__":
    execute(Path(sys.argv[1]), sys.argv[2])
