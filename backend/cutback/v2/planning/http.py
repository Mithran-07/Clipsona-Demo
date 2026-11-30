"""Short-lived, actor-scoped reviews. SQLite owns durable approval receipts."""

import asyncio
import hashlib
import secrets
import threading
import time
from uuid import UUID

from fastapi import Request
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from .. import edit_transactions, projects, store
from ..analysis.contracts import AnalysisBundle
from ..analysis.pipeline import fingerprint, inventory
from ..assets.service import Scope
from ..projects import Problem
from .contracts import Generate
from .planner import plan, transaction

TTL = 600
MAX_REVIEWS = 64
BASE = "/api/v2/workspaces/{w}/projects/{p}/first-cuts"


def load_bundle(db, w, p, analysis_id, bundle_id):
    row = db.execute(
        "SELECT state,bundle FROM analysis_jobs WHERE workspace_id=? AND project_id=? AND id=?", (w, p, analysis_id)
    ).fetchone()
    if not row:
        raise Problem(404, "ANALYSIS_NOT_FOUND")
    if row["state"] != "completed":
        raise Problem(409, "ANALYSIS_NOT_READY")
    try:
        bundle = AnalysisBundle.model_validate_json(row["bundle"])
    except ValidationError:
        raise Problem(409, "INVALID_STORED_ANALYSIS") from None
    if (bundle.workspace_id, bundle.project_id, bundle.bundle_id) != (w, p, bundle_id):
        raise Problem(409, "ANALYSIS_BUNDLE_MISMATCH")
    return bundle


def verify(media, scope, bundle, *, content, deadline):
    items = inventory(media, scope, bundle.inputs)
    if fingerprint(scope, bundle.inputs, items) != bundle.bundle_id:
        raise Problem(409, "ANALYSIS_IDENTITY_CHANGED")
    for s in bundle.sources:
        r, m = items[s.metadata.id]
        if (
            r != s.metadata
            or m["original_sha256"] != s.original_sha256
            or m["normalized"]["sha256"] != s.master_sha256
            or m["derivative_identity"] != s.derivative_identity
        ):
            raise Problem(409, "SOURCE_IDENTITY_CHANGED")
    for r in bundle.profile.references:
        if items[r.metadata.id][0] != r.metadata or items[r.metadata.id][1]["normalized"]["sha256"] != r.master_sha256:
            raise Problem(409, "REFERENCE_IDENTITY_CHANGED")
    if bundle.music and items[bundle.music.asset_id][1]["normalized"]["sha256"] != bundle.music.master_sha256:
        raise Problem(409, "MUSIC_IDENTITY_CHANGED")
    if content:
        for aid, (_, m) in items.items():
            for variant, size, sha in [
                ("source", m["original_bytes"], m["original_sha256"]),
                ("normalized", m["normalized"]["bytes"], m["normalized"]["sha256"]),
            ]:
                resolved = media.resolve(scope, aid, variant)
                digest = hashlib.sha256()
                if resolved.path.is_symlink() or resolved.size != size:
                    raise Problem(409, "ANALYSIS_MEDIA_CHANGED")
                with resolved.path.open("rb") as f:
                    while chunk := f.read(1024 * 1024):
                        if time.monotonic() > deadline:
                            raise Problem(503, "PLANNER_TIMEOUT")
                        digest.update(chunk)
                if digest.hexdigest() != sha:
                    raise Problem(409, "ANALYSIS_MEDIA_CHANGED")


def connect(app, path, scoped, reply):
    reviews = {}
    lock = threading.Lock()

    def check_access(w, p, request):
        with scoped(path, request, w, project=p, require_editor=True):
            pass

    def process(w, p, request, action, pid=None, body=None):
        write = action != "read"
        with scoped(path, request, w, project=p, require_editor=write):
            pass
        if not lock.acquire(timeout=0.25):
            raise Problem(429, "PLANNER_BUSY")
        try:
            now = time.monotonic()
            for k in [k for k, v in reviews.items() if now >= v[0]]:
                del reviews[k]
            with scoped(path, request, w, project=p, write=action == "approve", require_editor=write) as (
                db,
                actor,
                row,
            ):
                scope = Scope(actor, w, p)
                key = None
                if write:
                    try:
                        key = str(UUID(request.headers.get("Idempotency-Key", "")))
                    except ValueError:
                        raise Problem(422, "IDEMPOTENCY_KEY_REQUIRED") from None
                tag = request.headers.get("If-Match")
                if action in ("create", "approve") and tag is None:
                    raise Problem(428, "IF_MATCH_REQUIRED")

                def check_base(base):
                    if row["head"] != base or tag != f'"rev-{base}"':
                        raise Problem(412, "STALE_REVISION", current_revision=row["head"])
                    if base != 1:
                        raise Problem(409, "PRISTINE_PROJECT_REQUIRED")

                if action == "create":
                    # An expired or discarded review must never acquire new content under its old approval URL.
                    prior = next((v for v in reviews.values() if v[1] == scope and v[4] == key), None)
                    fp = store.digest(store.canonical([body.model_dump(), tag]))
                    if prior and prior[2] != fp:
                        raise Problem(409, "KEY_REUSED")
                    check_base(body.base_revision)
                    if prior:
                        return reply(prior[3].model_dump(), 200, body.base_revision)
                    if len(reviews) >= MAX_REVIEWS:
                        raise Problem(429, "REVIEW_CAPACITY")
                    bundle = load_bundle(db, w, p, body.analysis_id, body.bundle_id)
                    verify(app.state.media, scope, bundle, content=False, deadline=now + 15)
                    pid = secrets.token_hex(16)
                    draft = plan(bundle, body, pid)
                    packet = transaction(bundle, draft)
                    base = projects.version(db, w, p, body.base_revision)
                    edit_transactions.evaluate(base, packet, edit_transactions.catalog(db, base, packet))
                    if time.monotonic() > now + 15:
                        raise Problem(503, "PLANNER_TIMEOUT")
                    reviews[pid] = (now + TTL, scope, fp, draft, key)
                    return reply(draft.model_dump(), 200, base.revision)

                def find():
                    item = reviews.get(pid)
                    if not item or item[1] != scope:
                        raise Problem(404, "REVIEW_EXPIRED_OR_UNAVAILABLE")
                    return item[3]

                if action == "read":
                    response = reply(find().model_dump())
                    response.headers["Cache-Control"] = "private, no-store"
                    return response
                if action == "discard":
                    if pid in reviews and reviews[pid][1] == scope:
                        del reviews[pid]
                    return reply({"discarded": True})

                def approve():
                    draft = find()
                    check_base(draft.base_revision)
                    bundle = load_bundle(db, w, p, draft.analysis_id, draft.bundle_id)
                    verify(app.state.media, scope, bundle, content=True, deadline=now + 15)
                    packet = transaction(bundle, draft)
                    lineage = {
                        d.id: dict(
                            reason=f"{d.reason} Proposal {draft.proposal_id}, bundle {bundle.bundle_id}.",
                            evidence_ids=[d.candidate_id, *d.evidence_ids],
                            origin="heuristic",
                        )
                        for d in draft.decisions
                    }
                    doc = edit_transactions.publish_first_cut(db, scope, packet, key, lineage)
                    return [doc, 200, doc["revision"]]

                result = projects.receipt(
                    db, (w, actor, "POST " + request.url.path, key), store.digest(store.canonical([pid, tag])), approve
                )
                return reply(*result)
        finally:
            lock.release()

    async def read(request, limit):
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            raise Problem(415, "JSON_REQUIRED")
        data = bytearray()
        try:
            async with asyncio.timeout(5):
                async for chunk in request.stream():
                    if len(data) + len(chunk) > limit:
                        raise Problem(413, "PLANNING_REQUEST_LIMIT")
                    data.extend(chunk)
        except (TimeoutError, ClientDisconnect):
            raise Problem(408, "INCOMPLETE_REQUEST") from None
        return data

    @app.post(BASE)
    async def create(w: str, p: str, request: Request):
        await run_in_threadpool(check_access, w, p, request)
        raw = await read(request, 8192)
        try:
            body = Generate.model_validate_json(raw)
        except ValidationError as exc:
            raise Problem(422, "INVALID_PREFERENCES", detail=exc.errors(include_input=False)[0]["msg"]) from exc
        return await run_in_threadpool(process, w, p, request, "create", None, body)

    @app.get(BASE + "/{pid}")
    def get(w: str, p: str, pid: str, request: Request):
        return process(w, p, request, "read", pid)

    @app.post(BASE + "/{pid}/approve")
    async def approve(w: str, p: str, pid: str, request: Request):
        from ..api import Restore

        await run_in_threadpool(check_access, w, p, request)

        try:
            Restore.model_validate_json(await read(request, 256))
        except ValidationError:
            raise Problem(422, "APPROVAL_BODY_MUST_BE_EMPTY") from None
        return await run_in_threadpool(process, w, p, request, "approve", pid)

    @app.delete(BASE + "/{pid}")
    def discard(w: str, p: str, pid: str, request: Request):
        return process(w, p, request, "discard", pid)
