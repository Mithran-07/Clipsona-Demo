"""Private, role-scoped analysis API."""

import asyncio
import json
from uuid import UUID, uuid4

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from .. import projects, store
from ..assets.service import Scope
from ..projects import Problem
from .contracts import Selection
from .jobs import MAX_JOBS

ROUTE = "/api/v2/workspaces/{w}/projects/{p}/analyses"
FIELDS = "id,state,stage,created_at,started_at,finished_at,error_code"


def connect(app, jobs, scoped):
    path = jobs.path

    def scope_for(w, p, request):
        with scoped(path, request, w, project=p, require_editor=True) as (_, actor, _):
            return Scope(actor, w, p)

    def submit(w, p, request, scope, inputs):
        from .pipeline import fingerprint, inventory

        try:
            key = str(UUID(request.headers.get("Idempotency-Key", "")))
        except ValueError:
            raise Problem(422, "IDEMPOTENCY_KEY_REQUIRED") from None
        items = inventory(app.state.media, scope, inputs)
        cache = fingerprint(scope, inputs, items)
        with scoped(path, request, w, project=p, write=True) as (db, actor, _):

            def admit():
                row = db.execute(
                    "SELECT id FROM analysis_jobs WHERE workspace_id=? AND project_id=? AND cache_key=? AND state!='failed'",
                    (w, p, cache),
                ).fetchone()
                if db.execute("SELECT count(*) FROM requests WHERE operation LIKE '%/analyses'").fetchone()[0] >= 4096:
                    raise Problem(413, "ANALYSIS_RECEIPT_LIMIT")
                if row:
                    return row["id"]
                if db.execute("SELECT 1 FROM analysis_jobs WHERE state IN ('queued','running')").fetchone():
                    raise Problem(429, "ANALYSIS_WORKER_BUSY")
                if db.execute("SELECT count(*) FROM analysis_jobs").fetchone()[0] >= MAX_JOBS:
                    raise Problem(413, "ANALYSIS_HISTORY_LIMIT")
                job = uuid4().hex
                db.execute(
                    "INSERT INTO analysis_jobs(id,workspace_id,project_id,actor,cache_key,inputs,state,stage,created_at) VALUES(?,?,?,?,?,?,'queued','queued',?)",
                    (job, w, p, actor, cache, inputs.model_dump_json(), store.stamp()),
                )
                return job

            identity = (w, actor, request.method + " " + request.url.path, key)
            job = projects.receipt(db, identity, store.digest(store.canonical(inputs.model_dump())), admit)
            row = db.execute(f"SELECT {FIELDS} FROM analysis_jobs WHERE id=?", (job,)).fetchone()
        jobs.wake.set()
        return dict(row)

    @app.post(ROUTE, status_code=202)
    async def start(w: str, p: str, request: Request):
        scope = await run_in_threadpool(scope_for, w, p, request)
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            raise Problem(415, "ANALYSIS_JSON_REQUIRED")
        data = bytearray()
        try:
            async with asyncio.timeout(5):
                async for chunk in request.stream():
                    if len(data) + len(chunk) > 8192:
                        raise Problem(413, "ANALYSIS_REQUEST_LIMIT")
                    data.extend(chunk)
            inputs = Selection.model_validate_json(data)
        except (ValidationError, ClientDisconnect):
            raise Problem(422, "INVALID_ANALYSIS_INPUTS") from None
        except TimeoutError:
            raise Problem(408, "ANALYSIS_REQUEST_TIMEOUT") from None
        return await run_in_threadpool(submit, w, p, request, scope, inputs)

    def private(payload):
        return JSONResponse(payload, headers={"Cache-Control": "private, no-store"})

    @app.get(ROUTE)
    def history(w: str, p: str, request: Request):
        with scoped(path, request, w, project=p) as (db, _, _):
            rows = db.execute(
                f"SELECT {FIELDS} FROM analysis_jobs WHERE workspace_id=? AND project_id=? ORDER BY created_at DESC",
                (w, p),
            )
            return private({"items": list(map(dict, rows)), "next_cursor": None})

    def get(w, p, job, request, content=False):
        with scoped(path, request, w, project=p) as (db, _, _):
            row = db.execute(
                f"SELECT {FIELDS}{',bundle' if content else ''} FROM analysis_jobs WHERE workspace_id=? AND project_id=? AND id=?",
                (w, p, job),
            ).fetchone()
        if row is None:
            raise Problem(404, "ANALYSIS_NOT_FOUND")
        if content:
            if row["state"] != "completed":
                raise Problem(409, "ANALYSIS_NOT_READY")
            return json.loads(row["bundle"])
        return dict(row)

    @app.get(ROUTE + "/{job}")
    def status(w: str, p: str, job: str, request: Request):
        return private(get(w, p, job, request))

    @app.get(ROUTE + "/{job}/bundle")
    def bundle(w: str, p: str, job: str, request: Request):
        return private(get(w, p, job, request, True))

    @app.get(ROUTE + "/{job}/profile")
    def profile(w: str, p: str, job: str, request: Request):
        return private(get(w, p, job, request, True)["profile"])

    @app.get(ROUTE + "/{job}/sources/{asset}")
    def source(w: str, p: str, job: str, asset: str, request: Request):
        for record in get(w, p, job, request, True)["sources"]:
            if record["metadata"]["id"] == asset:
                return private(record)
        raise Problem(404, "ANALYSIS_SOURCE_NOT_FOUND")
