"""Local-only pairing and session checks for the standalone V2 application."""

import secrets
import time
from collections import deque
from datetime import UTC, datetime
from threading import Lock
from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import Response

from .projects import Problem
from .store import digest, transaction
from .timeline import Wire

COOKIE = "cutback_v2_session"
LOCAL_HOSTS = ["localhost", "127.0.0.1"]
ORIGINS = {f"http://{host}:{port}" for host in LOCAL_HOSTS for port in (8000, 5173)}


class Pair(Wire):
    code: str


def error_response(status, code, fields):
    return JSONResponse(
        {"error": {"code": code, "message": code.replace("_", " ").lower(), "fields": fields, "request_id": uuid4().hex}},
        status,
    )


def actor_for(db, request: Request) -> str:
    token = request.cookies.get(COOKIE, "")
    row = db.execute(
        "SELECT user_id FROM sessions WHERE token_hash=? AND expires>?", (digest(token), int(time.time()))
    ).fetchone()
    if row is None:
        raise Problem(401, "SESSION_REQUIRED")
    if request.method not in ("GET", "HEAD"):
        supplied = request.headers.get("X-CSRF-Token", "").encode()
        if not secrets.compare_digest(digest("csrf:" + token).encode(), supplied):
            raise Problem(403, "CSRF")
    return row[0]


def session_view(db, user, token):
    row = db.execute(
        "SELECT u.display_name,s.expires FROM sessions s JOIN users u ON s.user_id=u.id WHERE s.token_hash=?",
        (digest(token),),
    ).fetchone()
    return {
        "user": {"id": user, "display_name": row[0]},
        "csrf_token": digest("csrf:" + token),
        "expires_at": datetime.fromtimestamp(row[1], UTC).isoformat().replace("+00:00", "Z"),
    }


def setup_access(app, path):
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=LOCAL_HOSTS)
    attempts = deque()
    lock = Lock()

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        if not request.client or request.client.host not in ("127.0.0.1", "::1"):
            return error_response(403, "LOOPBACK_ONLY", {})
        if request.method not in ("GET", "HEAD") and request.headers.get("origin") not in ORIGINS:
            return error_response(403, "ORIGIN_DENIED", {})
        return await call_next(request)

    @app.post("/api/v2/session")
    def pair(body: Pair, request: Request):
        with lock:
            now = time.monotonic()
            while attempts and attempts[0] <= now - 60:
                attempts.popleft()
            if len(attempts) >= 10:
                raise Problem(429, "PAIR_RATE_LIMIT")
            attempts.append(now)
        with transaction(path, write=True) as db:
            now = int(time.time())
            row = db.execute(
                "DELETE FROM pairing WHERE token_hash=? AND expires>? RETURNING user_id", (digest(body.code), now)
            ).fetchone()
            if row is None:
                raise Problem(401, "INVALID_CODE")
            token = secrets.token_urlsafe(32)
            db.execute(
                "DELETE FROM sessions WHERE token_hash=? OR expires<=?", (digest(request.cookies.get(COOKIE, "")), now)
            )
            db.execute("INSERT INTO sessions VALUES(?,?,?)", (digest(token), row[0], now + 8 * 3600))
            response = JSONResponse(session_view(db, row[0], token))
            response.set_cookie(COOKIE, token, httponly=True, samesite="strict", max_age=8 * 3600, path="/api/v2")
            return response

    @app.get("/api/v2/session")
    def session(request: Request):
        with transaction(path) as db:
            return session_view(db, actor_for(db, request), request.cookies[COOKIE])

    @app.delete("/api/v2/session")
    def logout(request: Request):
        with transaction(path, write=True) as db:
            if request.cookies.get(COOKIE):
                actor_for(db, request)
                db.execute("DELETE FROM sessions WHERE token_hash=?", (digest(request.cookies[COOKIE]),))
            response = Response(status_code=204)
            response.delete_cookie(COOKIE, path="/api/v2")
            return response
