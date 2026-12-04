"""Authenticated HTTP adapter for the private V2 media worker."""

import asyncio
import unicodedata
from dataclasses import dataclass
from threading import BoundedSemaphore
from uuid import UUID

from fastapi import Request
from fastapi.responses import Response, StreamingResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect

from . import store
from .access import ORIGINS, actor_for
from .assets.service import MediaService, Scope, authorize
from .projects import Problem
from .timeline import MediaRef

ROUTE = "/api/v2/workspaces/{w}/projects/{p}/assets"
OVERHEAD = 64 * 1024
READ_SECONDS = 90


@dataclass(frozen=True)
class Receipt:
    request: Request
    scope: Scope
    key: str
    label: str
    kind: str

    @property
    def identity(self):
        s = self.scope
        return (s.workspace, s.actor, f"POST {ROUTE.format(w=s.workspace, p=s.project)}", self.key)

    def fingerprint(self, sha):
        return store.digest(store.canonical([sha, self.kind, self.label, True]))

    def replay(self, db, sha):
        actor_for(db, self.request)
        row = db.execute(
            "SELECT digest,result FROM requests WHERE workspace_id=? AND actor=? AND operation=? AND key=?",
            self.identity,
        ).fetchone()
        if not row:
            return None
        if row[0] != self.fingerprint(sha):
            raise Problem(409, "KEY_REUSED")
        return MediaRef.model_validate_json(row[1])

    def record(self, db, sha, ref):
        actor_for(db, self.request)
        db.execute(
            "INSERT INTO requests VALUES(?,?,?,?,?,?)", (*self.identity, self.fingerprint(sha), ref.model_dump_json())
        )


class UploadParser(MultiPartParser):
    """Bound parser overhead even for a chunked request with a tiny file."""

    def __init__(self, request, limit):
        self.limit = limit
        self.total = self.file_bytes = self.header_bytes = 0
        self.finished = False

        async def bounded():
            async for chunk in request.stream():
                self.total += len(chunk)
                if self.total > limit + OVERHEAD:
                    raise Problem(413, "REQUEST_LIMIT")
                for pos in range(0, len(chunk), OVERHEAD):
                    block = chunk[pos : pos + OVERHEAD]
                    self.total_consumed += len(block)
                    yield block
                    # A parser can retain a partial boundary until the next chunk.
                    if self.total_consumed - self.file_bytes > OVERHEAD + 256:
                        raise Problem(413, "MULTIPART_OVERHEAD")

        self.total_consumed = 0
        super().__init__(request.headers, bounded(), max_files=1, max_fields=2, max_part_size=64)

    def on_header_field(self, data, start, end):
        self.charge_header(end - start)
        super().on_header_field(data, start, end)

    def on_header_value(self, data, start, end):
        self.charge_header(end - start)
        super().on_header_value(data, start, end)

    def charge_header(self, size):
        self.header_bytes += size
        if self.header_bytes > 8192:
            raise Problem(413, "PART_HEADERS_LIMIT")

    def on_part_data(self, data, start, end):
        if self._current_part.file is not None:
            self.file_bytes += end - start
            if self.file_bytes > self.limit:
                raise Problem(413, "FILE_LIMIT")
        super().on_part_data(data, start, end)

    def close_spools(self):
        # An interrupted final part may own a spool that never reached FormData.
        for spool in self._files_to_close_on_error:
            spool.close()

    def on_end(self):
        self.finished = True


def connect_media(app, path):
    service = MediaService(path)
    service.cleanup()
    app.state.media = service
    slots = BoundedSemaphore(2)

    def scope_for(request, w, p, write=False):
        with store.transaction(path) as db:
            scope = Scope(actor_for(db, request), w, p)
            authorize(db, scope, write=write)
            return scope

    @app.post(ROUTE, status_code=201)
    async def upload(w: str, p: str, request: Request):
        scope = await run_in_threadpool(scope_for, request, w, p, True)
        try:
            key = str(UUID(request.headers.get("Idempotency-Key", "")))
        except ValueError as exc:
            raise Problem(422, "IDEMPOTENCY_KEY_REQUIRED") from exc
        limit = service.limits.file_bytes
        length = request.headers.get("Content-Length")
        if length is not None and (
            not length.isascii() or not length.isdecimal() or len(length) > 12 or int(length) > limit + OVERHEAD
        ):
            raise Problem(413, "REQUEST_LIMIT")
        content_type = request.headers.get("Content-Type", "")
        if len(content_type) > 512 or content_type.partition(";")[0].strip().lower() != "multipart/form-data":
            raise Problem(415, "MULTIPART_REQUIRED")
        if not slots.acquire(blocking=False):
            raise Problem(429, "UPLOAD_BUSY")
        parser = UploadParser(request, limit)
        try:
            async with asyncio.timeout(READ_SECONDS):
                form = await parser.parse()
            try:
                if not parser.finished:
                    raise Problem(422, "INCOMPLETE_UPLOAD")
                if parser.total - parser.file_bytes > OVERHEAD:
                    raise Problem(413, "MULTIPART_OVERHEAD")
                if sorted(name for name, _ in form.multi_items()) != ["file", "kind", "rights_confirmed"]:
                    raise Problem(422, "UPLOAD_FIELDS")
                file, kind = form["file"], form["kind"]
                if not isinstance(file, UploadFile) or kind not in ("music", "video"):
                    raise Problem(422, "INVALID_MEDIA_DESCRIPTION")
                if form["rights_confirmed"] != "true":
                    raise Problem(422, "MEDIA_RIGHTS_REQUIRED")
                label = unicodedata.normalize(
                    "NFC", (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
                ).strip()
                receipt = Receipt(request, scope, key, label, kind)
                ref = await run_in_threadpool(
                    service.ingest, scope, file.file, label, kind, rights_confirmed=True, receipt=receipt
                )
                return {"asset": ref, "preview_url": f"{ROUTE.format(w=w, p=p)}/{ref.id}/content?variant=proxy"}
            finally:
                await form.close()
        except (MultiPartException, ClientDisconnect) as exc:
            raise Problem(422, "INVALID_MULTIPART") from exc
        except TimeoutError as exc:
            raise Problem(408, "UPLOAD_TIMEOUT") from exc
        finally:
            parser.close_spools()
            slots.release()

    @app.api_route(ROUTE + "/{a}/content", methods=["GET", "HEAD"])
    def content(w: str, p: str, a: str, request: Request, variant: str = "proxy"):
        scope = scope_for(request, w, p)
        if request.headers.get("origin") and request.headers["origin"] not in ORIGINS:
            raise Problem(403, "ORIGIN_DENIED")
        ranges = request.headers.getlist("range")
        stream = service.stream(scope, a, variant, ",".join(ranges) if ranges else None)
        headers = {**stream.headers, "Cross-Origin-Resource-Policy": "same-origin"}
        status = 206 if stream.partial else 200
        if request.method == "HEAD":
            return Response(status_code=status, headers=headers)
        return StreamingResponse(stream.chunks(), status_code=status, headers=headers)
