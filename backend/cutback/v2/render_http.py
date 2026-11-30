"""Authorized creation, history and streaming for saved revision renders."""

import asyncio
import json
from typing import Annotated
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import Query, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import Field, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from . import rendering, store
from .access import ORIGINS, actor_for
from .assets.service import Resolved, Scope, authorize, stream_slice
from .projects import Problem
from .timeline import Wire

ROUTE = "/api/v2/workspaces/{w}/projects/{p}/renders"
BODY_CAP = 4096
BODY_TIMEOUT = 5
OUTPUT_FIELDS = (
    "width",
    "height",
    "fps",
    "video_codec",
    "audio_codec",
    "sample_rate",
    "size_bytes",
    "sha256",
    "pixel_format",
    "channels",
    "fast_start",
    "audio_samples",
    "decoded_audio_samples",
)


class RenderRequest(Wire):
    revision: Annotated[int, Field(ge=1, le=2**31 - 1)]


def _view(row):
    job = {
        name: row[name]
        for name in (
            "id",
            "workspace_id",
            "project_id",
            "revision",
            "timeline_digest",
            "snapshot_digest",
            "state",
            "created_at",
            "started_at",
            "finished_at",
            "error_code",
        )
    }
    job["output"] = job["content_url"] = None
    if row["state"] == "completed":
        output = json.loads(row["output"])
        job["output"] = {key: output[key] for key in OUTPUT_FIELDS}
        job["output"]["frames"] = output["frame_count"]
        job["output"]["duration_seconds"] = output["frame_count"] / output["fps"]
        w = quote(row["workspace_id"], safe="")
        p = quote(row["project_id"], safe="")
        job["content_url"] = f"{ROUTE.format(w=w, p=p)}/{row['id']}/content"
    return job


def connect_renders(app, jobs):
    def scope_for(db, w, p, request, *, write=False):
        origin = request.headers.get("origin")
        if origin and origin not in ORIGINS:
            raise Problem(403, "ORIGIN_DENIED")
        scope = Scope(actor_for(db, request), w, p)
        authorize(db, scope, write=write)
        return scope

    def write_scope(w, p, request):
        with store.transaction(jobs.database) as db:
            return scope_for(db, w, p, request, write=True)

    def queue_job(w, p, scope, key, body, request):
        with store.transaction(jobs.database) as db:
            identity = (w, scope.actor, f"POST {p}/renders", key)
            fingerprint = store.digest(store.canonical(body.model_dump()))
            existing = jobs.receipt(db, identity, fingerprint)
            if existing:
                return _view(jobs.get(db, w, p, existing))
        # Hashing and file checks do not hold the SQLite write lock.
        manifest = rendering.compile_manifest(app.state.media, scope, body.revision, uuid4().hex)
        with store.transaction(jobs.database, write=True) as db:
            scope_for(db, w, p, request, write=True)
            job = jobs.admit(db, w, p, scope.actor, manifest, identity, fingerprint)
        jobs.wake.set()
        return _view(job)

    @app.post(ROUTE, status_code=202)
    async def create(w: str, p: str, request: Request):
        scope = await run_in_threadpool(write_scope, w, p, request)
        try:
            key = str(UUID(request.headers.get("Idempotency-Key", "")))
        except ValueError:
            raise Problem(422, "IDEMPOTENCY_KEY_REQUIRED") from None
        content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise Problem(415, "RENDER_JSON_REQUIRED")
        body = bytearray()
        try:
            async with asyncio.timeout(BODY_TIMEOUT):
                async for chunk in request.stream():
                    if len(body) + len(chunk) > BODY_CAP:
                        raise Problem(413, "RENDER_REQUEST_TOO_LARGE")
                    body.extend(chunk)
            parsed = RenderRequest.model_validate_json(body)
        except (ClientDisconnect, ValidationError):
            raise Problem(422, "INVALID_REQUEST") from None
        except TimeoutError:
            raise Problem(408, "RENDER_REQUEST_TIMEOUT") from None
        return await run_in_threadpool(queue_job, w, p, scope, key, parsed, request)

    @app.get(ROUTE)
    def history(
        w: str,
        p: str,
        request: Request,
        cursor: Annotated[str, Query(max_length=32)] = "",
        limit: Annotated[int, Query(ge=1, le=50)] = 50,
    ):
        with store.transaction(jobs.database) as db:
            scope_for(db, w, p, request)
            after = jobs.get(db, w, p, cursor) if cursor else None
            order = (after["created_at"], after["id"]) if after else ("~", "~")
            rows = db.execute(
                "SELECT * FROM render_jobs WHERE workspace_id=? AND project_id=? AND (created_at,id)<(?,?) "
                "ORDER BY created_at DESC,id DESC LIMIT ?",
                (w, p, *order, limit + 1),
            ).fetchall()
            return {
                "items": [_view(row) for row in rows[:limit]],
                "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None,
            }

    @app.get(ROUTE + "/{job_id}")
    def status(w: str, p: str, job_id: str, request: Request):
        with store.transaction(jobs.database) as db:
            scope_for(db, w, p, request)
            return _view(jobs.get(db, w, p, job_id))

    @app.api_route(ROUTE + "/{job_id}/content", methods=["GET", "HEAD"])
    def content(w: str, p: str, job_id: str, request: Request, download: bool = False):
        with store.transaction(jobs.database) as db:
            scope_for(db, w, p, request)
            job = jobs.get(db, w, p, job_id)
            if job["state"] != "completed":
                raise Problem(409, "RENDER_NOT_READY")
            artifact = jobs.artifact(job["id"])
            output = json.loads(job["output"])
        try:
            if artifact.stat().st_size != output["size_bytes"]:
                raise Problem(409, "RENDER_OUTPUT_UNAVAILABLE")
        except OSError:
            raise Problem(409, "RENDER_OUTPUT_UNAVAILABLE") from None
        ranges = request.headers.getlist("range")
        stream = stream_slice(
            Resolved(artifact, "video/mp4", output["size_bytes"]), ",".join(ranges) if ranges else None
        )
        headers = {**stream.headers, "Cross-Origin-Resource-Policy": "same-origin"}
        if download:
            headers["Content-Disposition"] = f'attachment; filename="clipsona-r{job["revision"]}.mp4"'
        status_code = 206 if stream.partial else 200
        if request.method == "HEAD":
            return Response(status_code=status_code, headers=headers)
        return StreamingResponse(stream.chunks(), status_code=status_code, headers=headers)
