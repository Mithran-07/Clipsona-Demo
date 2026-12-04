"""Actor-scoped reviews over CP2-A command transactions and durable revision receipts."""

import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Literal
from uuid import UUID

from fastapi import Request
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from .. import edit_contract as cmd
from .. import projects, store
from ..edit_transactions import execute_commands
from ..projects import Problem
from ..request_body import read_json
from ..timeline import ID, Positive, Wire
from .intents import Interpretation, RequestBody, Trim, compile_command, interpret, verify_scope

BASE = "/api/v2/workspaces/{w}/projects/{p}/assistant/proposals"
TTL = 600
CAPACITY = 64


class Proposal(Wire):
    contract_version: Literal[1] = 1
    proposal_id: ID
    workspace_id: ID
    project_id: ID
    base_revision: Positive
    instruction: str
    intent: Interpretation
    origin: Literal["deterministic", "mocked"]
    commands: list[cmd.Command]
    diff: dict
    warnings: list[str]
    unsupported: list[str]
    expires_at: str


@dataclass
class Review:
    scope: tuple
    key: str
    fingerprint: str
    expires: float
    proposal: Proposal
    packet: cmd.EditTransaction


def connect(app, path, scoped, reply):
    reviews = {}
    lock = Lock()

    def authorize(w, p, request):
        with scoped(path, request, w, project=p, require_editor=True):
            pass

    def handle(w, p, request, action, identifier=None, body=None):
        if not lock.acquire(timeout=0.25):
            raise Problem(429, "ASSISTANT_BUSY")
        try:
            now = time.monotonic()
            for expired in [i for i, r in reviews.items() if now >= r.expires]:
                del reviews[expired]
            with scoped(path, request, w, project=p, write=action == "approve", require_editor=True) as (
                db,
                actor,
                row,
            ):
                scope = (w, p, actor)
                tag = request.headers.get("If-Match")
                if action != "get":
                    try:
                        key = str(UUID(request.headers.get("Idempotency-Key", "")))
                    except ValueError:
                        raise Problem(422, "IDEMPOTENCY_KEY_REQUIRED") from None
                if action in ("create", "approve") and tag is None:
                    raise Problem(428, "IF_MATCH_REQUIRED")

                def base(revision):
                    if row["head"] != revision or tag != f'"rev-{revision}"':
                        raise Problem(412, "STALE_REVISION", current_revision=row["head"])
                    return projects.version(db, w, p, revision)

                def get():
                    review = reviews.get(identifier)
                    if not review or review.scope != scope:
                        raise Problem(404, "REVIEW_EXPIRED_OR_UNAVAILABLE")
                    return review

                if action == "get":
                    return reply(get().proposal.model_dump())
                if action == "discard":
                    if identifier in reviews and reviews[identifier].scope == scope:
                        del reviews[identifier]
                    return reply({"discarded": True})

                if action == "approve":

                    def publish():
                        review = get()
                        proposal = review.proposal
                        previous = base(proposal.base_revision)
                        # Immutable base + server-held packet = the exact reviewed operation.
                        result = execute_commands(
                            db,
                            previous,
                            review.packet,
                            actor,
                            commit=True,
                            scope_check=lambda a, b: verify_scope(a, b, proposal.intent),
                        )
                        return [result.model_dump(), 200, result.revision]

                    return reply(
                        *projects.receipt(
                            db,
                            (w, actor, "POST " + request.url.path, key),
                            store.digest(store.canonical([identifier, tag])),
                            publish,
                        )
                    )

                previous = base(body.base_revision)
                fingerprint = store.digest(store.canonical([body.model_dump(), tag]))
                for review in reviews.values():
                    if review.key == key and review.scope == scope:
                        if review.fingerprint != fingerprint:
                            raise Problem(409, "KEY_REUSED")
                        return reply(review.proposal.model_dump(), 200, previous.revision)
                if len(reviews) >= CAPACITY:
                    raise Problem(429, "REVIEW_CAPACITY")
                intent, origin = interpret(body)
                command = compile_command(previous, intent)
                target = intent.target
                selection = (
                    cmd.MusicSelection(kind="music")
                    if target.kind == "music"
                    else cmd.ItemSelection(**target.model_dump())
                )
                pid = secrets.token_hex(16)
                packet = cmd.EditTransaction(
                    contract_version=1,
                    operation_id=pid,
                    base_revision=previous.revision,
                    commands=[command],
                    selection=selection,
                )
                preview = execute_commands(
                    db, previous, packet, actor, commit=False, scope_check=lambda a, b: verify_scope(a, b, intent)
                )
                warnings = []
                if isinstance(intent.operation, Trim) and preview["diff"]["captions"]:
                    warnings.append("Shortening the timeline clips or removes the captions listed in this review.")
                proposal = Proposal(
                    proposal_id=pid,
                    workspace_id=w,
                    project_id=p,
                    base_revision=previous.revision,
                    instruction=body.instruction,
                    intent=intent,
                    origin=origin,
                    commands=[command],
                    diff=preview["diff"],
                    warnings=warnings,
                    unsupported=[],
                    expires_at=(datetime.now(UTC) + timedelta(seconds=TTL)).isoformat(),
                )
                reviews[pid] = Review(scope, key, fingerprint, time.monotonic() + TTL, proposal, packet)
                return reply(proposal.model_dump(), 200, previous.revision)
        finally:
            lock.release()

    async def receive(w, p, request, action, pid=None):
        await run_in_threadpool(authorize, w, p, request)
        model = RequestBody if action == "create" else Wire
        raw = await read_json(request, 4096 if action == "create" else 256, "ASSISTANT_REQUEST_LIMIT")
        try:
            body = model.model_validate_json(raw)
        except ValidationError:
            raise Problem(422, "INVALID_ASSISTANT_REQUEST") from None
        return await run_in_threadpool(handle, w, p, request, action, pid, body)

    @app.post(BASE)
    async def create(w: str, p: str, request: Request):
        return await receive(w, p, request, "create")

    @app.get(BASE + "/{pid}")
    def get(w: str, p: str, pid: str, request: Request):
        response = handle(w, p, request, "get", pid)
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.post(BASE + "/{pid}/approve")
    async def approve(w: str, p: str, pid: str, request: Request):
        return await receive(w, p, request, "approve", pid)

    @app.delete(BASE + "/{pid}")
    def discard(w: str, p: str, pid: str, request: Request):
        return handle(w, p, request, "discard", pid)
