"""Authorized preview, publication and trusted synthetic first-cut initialization."""

import asyncio
import hmac
import secrets
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import Request
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from . import edit_contract as c
from . import projects, store
from .assets.service import authorize
from .edit_commands import evaluate
from .edit_diff import diff
from .projects import Problem
from .timeline import MediaRef

ROUTE = "/api/v2/workspaces/{w}/projects/{p}/commands"
MAX_BYTES = 64 * 1024


def catalog(db, base, packet):
    ids = {a.id for a in base.assets}
    for cmd in packet.commands:
        if isinstance(cmd, (c.AddClip, c.ReplaceClip, c.SetMusic)):
            ids.add(cmd.asset_id)
    # Missing references are reported by the pure executor at their command index.
    params = ",".join("?" for _ in ids)
    rows = db.execute(
        f"SELECT metadata FROM assets WHERE workspace_id=? AND project_id=? AND id IN ({params})",
        (base.workspace_id, base.project_id, *ids),
    )
    refs = [MediaRef.model_validate_json(row[0]) for row in rows]
    return {a.id: a for a in refs}


def synthetic_first_cut(path, scope, payload, idempotency_key):
    """In-process planner entry. Caller supplies an authenticated principal, never an HTTP origin override."""
    if len(store.canonical(payload).encode()) > MAX_BYTES:
        raise Problem(413, "COMMAND_REQUEST_TOO_LARGE")
    packet = c.EditTransaction.model_validate(payload)
    key = str(UUID(idempotency_key))
    w, p = scope.workspace, scope.project
    with store.transaction(path, write=True) as db:
        authorize(db, scope, write=True)

        return projects.receipt(
            db,
            (w, scope.actor, f"internal:first-cut:{p}", key),
            store.digest(store.canonical(payload)),
            lambda: publish_first_cut(db, scope, packet, key),
        )


def publish_first_cut(db, scope, packet, key, lineage=None):
    """Publish a validated internal generation in the caller's authorized write transaction."""
    w, p = scope.workspace, scope.project
    head = projects.project_row(db, w, p)["head"]
    if head != packet.base_revision:
        raise Problem(412, "STALE_REVISION", current_revision=head)
    if head != 1 or packet.proposal_ref or packet.selection:
        raise Problem(409, "PRISTINE_PROJECT_REQUIRED")
    base = projects.version(db, w, p, head)
    allocated = []
    aliases = {}
    origins = {}
    for index, cmd in enumerate(packet.commands):
        if isinstance(cmd, (c.AddClip, c.AddCaption)):
            if cmd.id in aliases:
                raise Problem(422, "DUPLICATE_ID", command_index=index)
            name = store.canonical([w, p, scope.actor, packet.operation_id, key, index, cmd.type])
            stable_id = uuid5(NAMESPACE_URL, name).hex
            aliases[cmd.id] = stable_id
            if lineage is not None and isinstance(cmd, c.AddClip):
                origins[stable_id] = lineage[cmd.id]
            cmd = cmd.model_copy(update={"id": stable_id})
        elif lineage is not None and isinstance(cmd, (c.SetClipMute, c.SetClipGain)) and cmd.id in aliases:
            cmd = cmd.model_copy(update={"id": aliases[cmd.id]})
        elif not isinstance(cmd, c.SetMusic):
            raise Problem(422, "UNSUPPORTED_FIRST_CUT_COMMAND", command_index=index)
        allocated.append(cmd)
    plan = packet.model_copy(update={"commands": allocated})
    draft = evaluate(base, plan, catalog(db, base, plan))
    result = projects.save(db, w, p, scope.actor, head, draft, generated=True, lineage=origins)
    return result.model_dump()


def execute_commands(db, base, packet, actor, *, commit, scope_check=None):
    draft = evaluate(base, packet, catalog(db, base, packet), allow_trim_caption_ripple=scope_check is not None)
    if scope_check is not None:
        scope_check(base, draft)
    if commit:
        return projects.save(db, base.workspace_id, base.project_id, actor, base.revision, draft)
    proposed = projects.prepare(db, base, draft)
    return {"timeline": proposed.model_dump(), "diff": diff(base, proposed)}


async def read_packet(request):
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise Problem(415, "COMMAND_JSON_REQUIRED")
    body = bytearray()
    try:
        async with asyncio.timeout(5):
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_BYTES:
                    raise Problem(413, "COMMAND_REQUEST_TOO_LARGE")
                body.extend(chunk)
        return c.EditTransaction.model_validate_json(body)
    except ValidationError as error:
        issue = error.errors(include_input=False)[0]
        loc = issue["loc"]
        index = loc[1] if len(loc) > 1 and loc[0] == "commands" and isinstance(loc[1], int) else None
        raise Problem(422, "INVALID_TRANSACTION", command_index=index, path=list(loc), detail=issue["msg"]) from error
    except TimeoutError:
        raise Problem(408, "COMMAND_REQUEST_TIMEOUT") from None
    except ClientDisconnect:
        raise Problem(422, "INCOMPLETE_REQUEST") from None


def connect_commands(app, path, scoped, replay_or_apply, reply):
    signing_key = secrets.token_bytes(32)

    def check_access(w, p, request):
        with scoped(path, request, w, project=p, require_editor=True):
            pass

    def handle(w, p, request, packet, commit):
        with scoped(path, request, w, project=p, write=commit, require_editor=True) as (db, actor, row):
            tag = request.headers.get("If-Match")
            if tag is None:
                raise Problem(428, "IF_MATCH_REQUIRED")
            try:
                key = str(UUID(request.headers.get("Idempotency-Key", "")))
            except ValueError:
                raise Problem(422, "IDEMPOTENCY_KEY_REQUIRED") from None
            if "X-Draft-Job" in request.headers:
                raise Problem(422, "UNSUPPORTED_DRAFT_LINEAGE")

            def evaluate_base():
                head = row["head"]
                if tag != f'"rev-{head}"' or head != packet.base_revision:
                    raise Problem(412, "STALE_REVISION", current_revision=head)
                fingerprint = [w, p, actor, key, tag, packet.model_dump(exclude={"proposal_ref"})]
                ref = hmac.digest(signing_key, store.canonical(fingerprint).encode(), "sha256").hex()
                if packet.proposal_ref is not None and not hmac.compare_digest(packet.proposal_ref, ref):
                    raise Problem(422, "PROPOSAL_MISMATCH")
                base = projects.version(db, w, p, head)
                result = execute_commands(db, base, packet, actor, commit=commit)
                if commit:
                    return [result.model_dump(), 200, result.revision]
                return [dict(**result, proposal_ref=ref), 200, head]

            if commit:
                return replay_or_apply(db, actor, w, request, packet.model_dump(), evaluate_base)
            return reply(*evaluate_base())

    async def receive(w, p, request, commit):
        await run_in_threadpool(check_access, w, p, request)
        packet = await read_packet(request)
        return await run_in_threadpool(handle, w, p, request, packet, commit)

    @app.post(ROUTE + "/preview")
    async def preview(w: str, p: str, request: Request):
        return await receive(w, p, request, False)

    @app.post(ROUTE + "/commit")
    async def commit(w: str, p: str, request: Request):
        return await receive(w, p, request, True)
