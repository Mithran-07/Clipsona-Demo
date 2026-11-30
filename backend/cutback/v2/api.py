"""Loopback V2 application factory. No legacy routers, media mounts or public signup."""

import json
import os
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import Field

from . import projects
from .access import actor_for, error_response, setup_access
from .analysis.http import connect as connect_analysis
from .analysis.jobs import AnalysisJobs
from .assistant.http import connect as connect_assistant
from .edit_transactions import connect_commands
from .media_http import connect_media
from .planning.http import connect as connect_planning
from .projects import Problem
from .render_http import connect_renders
from .render_jobs import RenderJobs
from .store import canonical, digest, initialize, transaction
from .timeline import TimelineV1, Wire

BASE = "/api/v2/workspaces/{w}"
PROJECT = BASE + "/projects/{p}"
Limit = Annotated[int, Query(ge=1, le=50)]


class NewProject(Wire):
    name: Annotated[str, Field(min_length=1, max_length=120, pattern=r"\S")]
    mode: Literal["manual"] = "manual"
    brand_id: None = None
    brand_profile_version_id: None = None


class Restore(Wire):
    """The route identifies the revision; no client overrides are allowed."""


def database_path():
    return Path(os.getenv("CUTBACK_V2_DB", ".cutback-v2/projects.sqlite3")).resolve()


@contextmanager
def scoped(path, request, w, *, write=False, project=None, require_editor=False):
    with transaction(path, write=write) as db:
        actor = actor_for(db, request)
        membership = db.execute(
            "SELECT role FROM memberships WHERE workspace_id=? AND user_id=?", (w, actor)
        ).fetchone()
        if membership is None:
            raise Problem(404, "NOT_FOUND")
        if (write or require_editor) and membership[0] not in ("owner", "editor"):
            raise Problem(403, "EDITOR_REQUIRED")
        row = projects.project_row(db, w, project) if project is not None else None
        yield db, actor, row


def reply(payload, status=200, revision=None):
    headers = {"ETag": f'"rev-{revision}"'} if revision is not None else {}
    return JSONResponse(payload, status_code=status, headers=headers)


def replay_or_apply(db, actor, w, request, body, fn):
    key = request.headers.get("Idempotency-Key", "")
    try:
        key = str(UUID(key))
    except ValueError as exc:
        raise Problem(422, "IDEMPOTENCY_KEY_REQUIRED") from exc
    operation = f"{request.method} {request.url.path}"
    identity = (w, actor, operation, key)
    fingerprint = digest(canonical([body, request.headers.get("If-Match")]))
    return reply(*projects.receipt(db, identity, fingerprint, fn))


def page(items, limit, key):
    return {"items": items[:limit], "next_cursor": str(items[limit - 1][key]) if len(items) > limit else None}


def create_app(path: Path | None = None):
    path = database_path() if path is None else path
    initialize(path)
    jobs = RenderJobs(path)
    analyses = AnalysisJobs(path)

    @asynccontextmanager
    async def lifespan(app):
        async with jobs.lifespan(app), analyses.lifespan():
            yield

    app = FastAPI(title="Brand Cut local projects", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.render_jobs = jobs
    setup_access(app, path)
    connect_commands(app, path, scoped, replay_or_apply, reply)
    connect_media(app, path)
    connect_renders(app, jobs)
    connect_analysis(app, analyses, scoped)
    connect_planning(app, path, scoped, reply)
    connect_assistant(app, path, scoped, reply)

    @app.exception_handler(Problem)
    async def problem(request, exc):
        response = error_response(exc.status, exc.code, exc.fields)
        if exc.status == 416:
            response.headers["Content-Range"] = f"bytes */{exc.fields['size']}"
        if exc.status == 429:
            response.headers["Retry-After"] = "1"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        issues = [{"path": item["loc"], "message": item["msg"]} for item in exc.errors()]
        return error_response(422, "INVALID_REQUEST", issues)

    @app.exception_handler(sqlite3.OperationalError)
    async def unavailable(request, exc):
        if getattr(exc, "sqlite_errorname", None) in ("SQLITE_BUSY", "SQLITE_LOCKED"):
            return error_response(503, "DATABASE_BUSY", {})
        raise exc

    @app.get("/api/v2/workspaces")
    def workspaces(request: Request, cursor: str = "", limit: Limit = 50):
        with transaction(path) as db:
            actor = actor_for(db, request)
            rows = db.execute(
                "SELECT w.id,w.name,m.role FROM workspaces w JOIN memberships m ON w.id=m.workspace_id "
                "WHERE m.user_id=? AND w.id>? ORDER BY w.id LIMIT ?",
                (actor, cursor, limit + 1),
            )
            return page(list(map(dict, rows)), limit, "id")

    @app.post(BASE + "/projects")
    def new_project(w: str, body: NewProject, request: Request):
        with scoped(path, request, w, write=True) as (db, actor, _):
            return replay_or_apply(
                db, actor, w, request, body.model_dump(), lambda: [projects.create(db, w, body.name, actor), 201, 1]
            )

    @app.get(BASE + "/projects")
    def list_projects(w: str, request: Request, cursor: str = "", limit: Limit = 50):
        with scoped(path, request, w) as (db, _, _):
            rows = db.execute(
                "SELECT * FROM projects WHERE workspace_id=? AND id>? ORDER BY id LIMIT ?", (w, cursor, limit + 1)
            )
            items = [projects.summary(r, projects.version(db, w, r["id"], r["head"])) for r in rows]
            return page(items, limit, "id")

    @app.get(PROJECT)
    def project(w: str, p: str, request: Request):
        with scoped(path, request, w, project=p) as (db, _, row):
            return reply(projects.summary(row, projects.version(db, w, p, row["head"])), revision=row["head"])

    @app.get(PROJECT + "/timeline")
    def timeline(w: str, p: str, request: Request):
        with scoped(path, request, w, project=p) as (db, _, row):
            return reply(projects.version(db, w, p, row["head"]).model_dump(), revision=row["head"])

    def change(w, p, request, doc=None, restore=None):
        with scoped(path, request, w, write=True, project=p) as (db, actor, row):

            def apply():
                tag = request.headers.get("If-Match")
                if tag != f'''"rev-{row["head"]}"''':
                    raise Problem(412, "STALE_REVISION", current_revision=row["head"])
                result = projects.save(db, w, p, actor, row["head"], doc, restore)
                return [result.model_dump(), 200, result.revision]

            if "If-Match" not in request.headers:
                raise Problem(428, "IF_MATCH_REQUIRED")
            if request.headers.get("X-Draft-Job") is not None:
                raise Problem(422, "UNSUPPORTED_DRAFT_LINEAGE")
            return replay_or_apply(db, actor, w, request, doc.model_dump() if doc else {"restore": restore}, apply)

    @app.put(PROJECT + "/timeline")
    def save(w: str, p: str, body: TimelineV1, request: Request):
        return change(w, p, request, doc=body)

    @app.post(PROJECT + "/versions/{n}/restore")
    def restore(w: str, p: str, n: int, request: Request, body: Restore | None = None):
        return change(w, p, request, restore=n)

    @app.get(PROJECT + "/versions/{n}")
    def historical(w: str, p: str, n: int, request: Request):
        with scoped(path, request, w, project=p) as (db, _, _):
            return reply(projects.version(db, w, p, n).model_dump(), revision=n)

    @app.get(PROJECT + "/versions")
    def history(w: str, p: str, request: Request, cursor: int = 0, limit: Limit = 50):
        with scoped(path, request, w, project=p) as (db, _, _):
            rows = db.execute(
                "SELECT revision,source,author_id,json_extract(document,'$.updated_at') AS created_at "
                "FROM revisions WHERE workspace_id=? AND project_id=? AND revision>? "
                "ORDER BY revision LIMIT ?",
                (w, p, cursor, limit + 1),
            )
            return page([{**dict(r), "parent_revision": r["revision"] - 1 or None} for r in rows], limit, "revision")

    @app.get(PROJECT + "/assets")
    def list_assets(w: str, p: str, request: Request, cursor: str = "", limit: Limit = 50):
        with scoped(path, request, w, project=p) as (db, _, _):
            rows = db.execute(
                "SELECT metadata FROM assets WHERE workspace_id=? AND project_id=? AND id>? ORDER BY id LIMIT ?",
                (w, p, cursor, limit + 1),
            )
            return page([json.loads(r[0]) for r in rows], limit, "id")

    @app.get(BASE + "/assets/{a}")
    def asset(w: str, a: str, request: Request):
        with scoped(path, request, w) as (db, _, _):
            row = db.execute("SELECT metadata FROM assets WHERE workspace_id=? AND id=?", (w, a)).fetchone()
            if not row:
                raise Problem(404, "ASSET_NOT_FOUND")
            return json.loads(row[0])

    return app
