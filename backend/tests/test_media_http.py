"""Qualification of the HTTP adapter with real normalization and private SQLite state."""

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from uuid import uuid4

import pytest
from starlette.datastructures import Headers
from starlette.requests import ClientDisconnect, Request
from test_platform_v2 import BASE, client, key

from cp1b_fixtures import generate
from cutback.v2 import media_http, projects, store
from cutback.v2.api import create_app
from cutback.v2.assets import service
from cutback.v2.assets.service import OWNED


@pytest.fixture(scope="module")
def fixture_media(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("media-http") / "inputs")


@pytest.fixture
def operator(tmp_path):
    path = tmp_path / "registry.sqlite"
    app = create_app(path)
    with client(app) as c:
        csrf = c.post("/api/v2/session", json={"code": store.pairing_code(path)}).json()["csrf_token"]
        c.headers["X-CSRF-Token"] = csrf
        p = c.post(BASE, headers=key(), json={"name": "Integration"}).json()["id"]
        yield c, path, f"{BASE}/{p}/assets", app.state.media


def upload(c, url, path, headers=None, label="take.mp4", kind="video", rights="true"):
    fields = {"kind": kind}
    if rights is not None:
        fields["rights_confirmed"] = rights
    return c.post(
        url,
        headers=headers or key(),
        files={"file": (label, path.read_bytes(), "application/octet-stream")},
        data=fields,
    )


def test_receipt_restart_and_variants(operator, fixture_media):
    c, path, url, svc = operator
    headers = key()
    first = upload(c, url, fixture_media["a"], headers, label=" take.mp4 ")
    assert first.status_code == 201, first.text
    body = first.json()
    ref = body["asset"]
    assert ref["has_audio"] and ref["frame_count"] == 12 and ref["label"] == "take.mp4"
    other = upload(c, url, fixture_media["b"])
    assert other.status_code == 201 and other.json()["asset"]["id"] != ref["id"]
    assert len(c.get(url).json()["items"]) == 2
    orphan = svc.root / ("stage-" + uuid4().hex)
    orphan.mkdir()
    (orphan / "owner").write_text(OWNED)
    # Simulate a committed response that the caller never received, including process-local state loss.
    with client(create_app(path)) as recovered:
        assert not orphan.exists()
        recovered.cookies.update(c.cookies)
        recovered.headers["X-CSRF-Token"] = c.headers["X-CSRF-Token"]
        replay = upload(recovered, url, fixture_media["a"], headers)
        assert replay.status_code == 201 and replay.json() == body
        assert upload(recovered, url, fixture_media["b"], headers).status_code == 409
        assert upload(recovered, url, fixture_media["a"], headers, label="different").status_code == 409
        assert upload(recovered, url, fixture_media["a"], headers, kind="music").status_code == 409
        assert recovered.get(body["preview_url"].replace("proxy", "other")).status_code == 422
        for variant in ("source", "normalized", "proxy"):
            address = body["preview_url"].replace("variant=proxy", "variant=" + variant)
            full = recovered.get(address)
            assert full.status_code == 200 and full.headers["Content-Type"] == "video/mp4"
            assert full.headers["Cache-Control"] == "private, no-store" and full.headers["Accept-Ranges"] == "bytes"
            assert full.headers["X-Content-Type-Options"] == "nosniff"
            data = full.content
            if variant == "source":
                assert data == fixture_media["a"].read_bytes()
            for query, expected in [("bytes=0-99", data[:100]), ("bytes=400-", data[400:]), ("bytes=-23", data[-23:])]:
                partial = recovered.get(address, headers={"Range": query})
                assert partial.status_code == 206 and partial.content == expected
                head = recovered.head(address, headers={"Range": query})
                assert (
                    head.status_code == 206
                    and head.content == b""
                    and head.headers["Content-Range"] == partial.headers["Content-Range"]
                )
                assert int(head.headers["Content-Length"]) == len(expected)
            head = recovered.head(address)
            assert head.status_code == 200 and int(head.headers["Content-Length"]) == len(data) and head.content == b""
            for invalid in ("bytes=9999999-", "bytes=0-4,9-12"):
                bad = recovered.get(address, headers={"Range": invalid})
                assert bad.status_code == 416 and bad.headers["Content-Range"] == f"bytes */{len(data)}"
        with store.transaction(path, write=True) as db:
            row = db.execute("SELECT storage_key FROM assets WHERE id=?", (ref["id"],)).fetchone()
            (svc.root / row[0] / "preview.mp4").unlink()
        assert recovered.get(body["preview_url"]).status_code == 409
        with store.transaction(path, write=True) as db:
            db.execute("DELETE FROM memberships")
        assert upload(recovered, url, fixture_media["a"], headers).status_code == 404
        assert recovered.get(body["preview_url"]).status_code == 404


@pytest.mark.parametrize(
    "case,expected",
    [
        ("anonymous", 401),
        ("csrf", 403),
        ("origin", 403),
        ("viewer", 403),
        ("workspace", 404),
        ("project", 404),
        ("key", 422),
    ],
)
def test_admission_before_parsing(operator, case, expected, monkeypatch):
    c, path, url, _ = operator
    with store.transaction(path, write=True) as db:
        db.execute("INSERT INTO workspaces VALUES('foreign','Foreign')")
        foreign = projects.create(db, "foreign", "Foreign", "local")["id"]
        if case == "viewer":
            db.execute("UPDATE memberships SET role='viewer'")
    if case == "anonymous":
        c.cookies.clear()
    headers = key()
    if case == "csrf":
        headers["X-CSRF-Token"] = "invalid"
    if case == "origin":
        headers["Origin"] = "http://other.invalid"
    if case == "workspace":
        url = url.replace("w_demo", "foreign")
    if case == "project":
        url = f"{BASE}/{foreign}/assets"
    if case == "key":
        headers = {}

    def unexpected(*args, **kwargs):
        pytest.fail("unauthorized upload reached parser")

    monkeypatch.setattr(media_http.UploadParser, "__init__", unexpected)
    assert c.post(url, headers=headers, files={"file": ("x", b"x")}).status_code == expected


@pytest.mark.parametrize(
    "case",
    [
        "missing-rights",
        "false-rights",
        "extra-file",
        "bad-media",
        "oversize",
        "chunked",
        "overhead",
        "truncated",
        "deadline",
        "wrong-kind",
    ],
)
def test_rejected_body(operator, fixture_media, case, monkeypatch):
    c, path, url, svc = operator
    if case == "deadline":
        monkeypatch.setattr(media_http, "READ_SECONDS", 0)
    if case in ("chunked", "oversize", "overhead"):
        svc.limits = replace(svc.limits, file_bytes=1000)
    if case == "oversize":
        r = c.post(
            url,
            headers={**key(), "Content-Length": "999999", "Content-Type": "multipart/form-data; boundary=B"},
            content=b"",
        )
    elif case in ("chunked", "overhead", "truncated"):
        prefix = b'--B\r\nContent-Disposition: form-data; name="file"; filename="a.mp4"\r\n\r\n'
        chunks = [prefix, b"x" * 2048, b"\r\n--B--\r\n"]
        if case == "truncated":
            chunks = chunks[:-1]
        if case == "overhead":
            chunks = [prefix, b"x", b"\r\n--B--\r\n", b"z" * media_http.OVERHEAD]
        r = c.post(url, headers={**key(), "Content-Type": "multipart/form-data; boundary=B"}, content=iter(chunks))
    elif case == "extra-file":
        r = c.post(url, headers=key(), files=[("file", ("a", b"1")), ("file", ("b", b"2"))])
    else:
        r = upload(
            c,
            url,
            fixture_media["bad" if case == "bad-media" else "a"],
            rights={"missing-rights": None, "false-rights": "false"}.get(case, "true"),
            kind="music" if case == "wrong-kind" else "video",
        )
    assert r.status_code == (
        {"oversize": 413, "chunked": 413, "overhead": 413, "deadline": 408, "wrong-kind": 415}.get(case, 422)
    ), r.text
    assert "error" in r.json()
    assert not c.get(url).json()["items"]
    with store.transaction(path) as db:
        assert db.execute("SELECT count(*) FROM requests WHERE operation LIKE '%/assets'").fetchone()[0] == 0


def test_outstanding_request_limit(operator, monkeypatch):
    c, _, url, _ = operator
    entered = threading.Barrier(3, timeout=8)
    release = threading.Event()
    parse = media_http.UploadParser.parse

    async def delayed(parser):
        await asyncio.to_thread(entered.wait)
        assert await asyncio.to_thread(release.wait, 8)
        return await parse(parser)

    def post():
        return c.post(url, headers=key(), files={"file": ("empty", b"")})

    monkeypatch.setattr(media_http.UploadParser, "parse", delayed)
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(post) for _ in range(2)]
        try:
            entered.wait()
            rejected = post()
            assert rejected.status_code == 429 and rejected.json()["error"]["code"] == "UPLOAD_BUSY"
            assert rejected.headers["Retry-After"] == "1"
        finally:
            release.set()
        assert [r.result().status_code for r in pending] == [422, 422]


def test_interrupted_parser_closes_spool():
    async def exercise():
        chunks = iter(
            [
                {
                    "type": "http.request",
                    "body": b'--B\r\nContent-Disposition: form-data; name="file"; filename="a"\r\n\r\n' + b"x" * 2048,
                    "more_body": True,
                },
                {"type": "http.disconnect"},
            ]
        )

        async def receive():
            return next(chunks)

        request = Request(
            {"type": "http", "headers": Headers({"Content-Type": "multipart/form-data; boundary=B"}).raw}, receive
        )
        parser = media_http.UploadParser(request, 8192)
        with pytest.raises(ClientDisconnect):
            await parser.parse()
        assert parser._files_to_close_on_error and all(f.closed for f in parser._files_to_close_on_error)

    asyncio.run(exercise())


def test_publication_failure_can_retry(operator, fixture_media, monkeypatch):
    c, path, url, svc = operator
    headers = key()
    # Fail at commit *after* rename, receipt insertion and asset insertion.
    original = media_http.Receipt.record

    def fail(self, db, sha, ref):
        original(self, db, sha, ref)
        db.execute("UPDATE projects SET head=400 WHERE id=?", (self.scope.project,))

    with monkeypatch.context() as patch:
        patch.setattr(media_http.Receipt, "record", fail)
        assert upload(c, url, fixture_media["short"], headers).status_code == 503
    assert not c.get(url).json()["items"] and not list(svc.root.glob("*/manifest.json"))
    with store.transaction(path) as db:
        assert not db.execute("SELECT 1 FROM requests WHERE key=?", (headers["Idempotency-Key"],)).fetchone()
    assert upload(c, url, fixture_media["short"], headers).status_code == 201


def test_concurrent_duplicate(operator, fixture_media, monkeypatch):
    c, _, url, _ = operator
    entered, release = threading.Event(), threading.Event()
    prepare = service.prepare

    def gated(*args):
        entered.set()
        assert release.wait(8)
        return prepare(*args)

    monkeypatch.setattr(service, "prepare", gated)
    headers = key()
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(upload, c, url, fixture_media["a"], headers)
        try:
            assert entered.wait(8)
            assert upload(c, url, fixture_media["a"], headers).status_code == 429
        finally:
            release.set()
        first = running.result()
    assert first.status_code == 201
    assert upload(c, url, fixture_media["a"], headers).json() == first.json()
    assert len(c.get(url).json()["items"]) == 1
