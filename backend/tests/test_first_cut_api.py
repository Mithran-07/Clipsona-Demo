import json
import shutil
from concurrent.futures import ThreadPoolExecutor

import pytest
from test_analysis_api import complete
from test_platform_v2 import BASE, client, key

from cp1b_fixtures import generate
from cutback.v2 import projects, store
from cutback.v2.api import create_app
from cutback.v2.assets.service import Scope


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    root = tmp_path_factory.mktemp("planning-template")
    path = root / "db.sqlite"
    app = create_app(path)
    files = generate(root / "inputs")
    with client(app) as api:
        csrf = api.post("/api/v2/session", json={"code": store.pairing_code(path)}).json()["csrf_token"]
        api.headers["X-CSRF-Token"] = csrf
        project = api.post(BASE, json={"name": "Test"}, headers=key()).json()["id"]
        url = f"{BASE}/{project}"
        ids = {}
        for name in ["a", "short", "music"]:
            with files[name].open("rb") as f:
                ids[name] = app.state.media.ingest(
                    Scope("local", "w_demo", project),
                    f,
                    files[name].name,
                    "music" if name == "music" else "video",
                    rights_confirmed=True,
                ).id
        selected = {
            "references": [ids["short"]],
            "sources": [ids["a"]],
            "music": ids["music"],
            "rights_confirmed": True,
        }
        job = api.post(url + "/analyses", json=selected, headers=key()).json()["id"]
        assert complete(api, url + "/analyses", job)["state"] == "completed"
        bundle = api.get(url + "/analyses/" + job + "/bundle").json()
        body = dict(
            bundle_id=bundle["bundle_id"],
            analysis_id=job,
            base_revision=1,
            preferences=dict(
                duration_frames=10, caption="title", include_music=True, source_audio="mute", source_gain=400
            ),
        )
        cookie = dict(api.cookies)
    return root, url, body, csrf, cookie


@pytest.fixture
def context(template, tmp_path):
    root, url, body, csrf, cookie = template
    path = tmp_path / "db.sqlite"
    shutil.copyfile(root / "db.sqlite", path)
    shutil.copytree(root / "db.sqlite.media", tmp_path / "db.sqlite.media")
    app = create_app(path)
    with client(app) as api:
        api.cookies.update(cookie)
        api.headers["X-CSRF-Token"] = csrf
        yield api, path, url, body, app.state.media


def review(api, url, body):
    r = api.post(url + "/first-cuts", json=body, headers=key(1))
    assert r.status_code == 200, r.text
    return url + "/first-cuts/" + r.json()["proposal_id"]


def test_review_approval_and_historical_replay(context):
    api, path, url, body, _ = context
    h = key(1)
    r = api.post(url + "/first-cuts", json=body, headers=h)
    assert r.status_code == 200 and r.headers["ETag"] == '"rev-1"'
    assert api.post(url + "/first-cuts", json=body, headers=h).json() == r.json()
    assert api.post(url + "/first-cuts", json={**body, "preferences": {}}, headers=h).status_code == 409
    u = url + "/first-cuts/" + r.json()["proposal_id"]
    assert api.get(u).json() == r.json()
    assert api.get(url + "/timeline").json()["revision"] == 1
    receipt = key(1)
    pub = api.post(u + "/approve", json={}, headers=receipt)
    assert pub.status_code == 200 and pub.headers["ETag"] == '"rev-2"'
    doc = pub.json()
    for s, d in zip(doc["sequence"], r.json()["decisions"], strict=True):
        assert s["id"] != d["id"] and s["audio"] == {"gain_milli": 400, "mute": True}
        assert s["provenance"]["origin"] == "heuristic" and d["candidate_id"] in s["provenance"]["evidence_ids"]
    saved = doc.copy()
    saved["captions"] = [{**doc["captions"][0], "text": "human edit"}]
    assert api.put(url + "/timeline", json=saved, headers=key(2)).status_code == 200
    with client(create_app(path)) as reopened:
        reopened.cookies.update(api.cookies)
        reopened.headers["X-CSRF-Token"] = api.headers["X-CSRF-Token"]
        assert reopened.post(u + "/approve", json={}, headers=receipt).json() == doc
        assert reopened.post(u + "/approve", json={}, headers=key(1)).status_code == 404
        assert reopened.get(url + "/timeline").json()["revision"] == 3
    assert api.get(url + "/versions/2").json() == doc
    assert api.post(u + "/approve", json={}, headers={**receipt, "If-Match": '"rev-3"'}).status_code == 409


def test_two_approvals_conflict(context):
    api, _, url, body, _ = context
    urls = [review(api, url, body) for _ in range(2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda u: api.post(u + "/approve", headers=key(1), json={}).status_code, urls))
    assert sorted(statuses) == [200, 412]
    assert len(api.get(url + "/versions").json()["items"]) == 2


def test_stale_human_edit_and_existing_project(context):
    api, _, url, body, _ = context
    u = review(api, url, body)
    doc = api.get(url + "/timeline").json()
    # Make a real manual edit through the full-document service.
    asset = api.get(url + "/assets").json()["items"][0]
    doc["assets"] = [asset]
    assert api.put(url + "/timeline", json=doc, headers=key(1)).json()["revision"] == 2
    assert api.post(u + "/approve", json={}, headers=key(1)).status_code == 412
    assert api.post(url + "/first-cuts", json={**body, "base_revision": 2}, headers=key(2)).status_code == 409
    assert api.get(url + "/timeline").json()["assets"] == [asset]


def test_missing_foreign_and_unauthorized(context):
    api, path, url, body, _ = context
    wrong = api.post(BASE, json={"name": "Different"}, headers=key()).json()["id"]
    for endpoint in [f"{BASE}/{wrong}/first-cuts", url.replace("w_demo", "foreign") + "/first-cuts"]:
        assert api.post(endpoint, json=body, headers=key(1)).status_code == 404
    u = url + "/first-cuts"
    assert api.post(u, json={**body, "analysis_id": "absent"}, headers=key(1)).status_code == 404
    assert api.post(u, json={**body, "bundle_id": "0" * 64}, headers=key(1)).status_code == 409
    assert api.post(u, json=body, headers=key()).status_code == 428
    assert api.post(u, json=body, headers={**key(1), "X-CSRF-Token": "bad"}).status_code == 403
    assert api.post(u, json={**body, "origin": "gemini"}, headers=key(1)).status_code == 422
    assert api.post(u, json={"x": "y" * 9000}, headers=key(1)).status_code == 413
    proposal = review(api, url, body)
    assert api.post(proposal + "/approve", json={"decisions": []}, headers=key(1)).status_code == 422
    assert api.post(proposal + "/approve", json={}, headers=key()).status_code == 428
    with store.transaction(path, write=True) as db:
        db.execute("UPDATE memberships SET role='viewer'")
    assert api.post(proposal + "/approve", json={}, headers=key(1)).status_code == 403
    with client(create_app(path)) as guest:
        assert guest.get(proposal).status_code == 401


@pytest.mark.parametrize("field", ["registry", "master", "bytes", "original_bytes", "original", "derivative"])
def test_changed_identity_rejected(context, field):
    api, path, url, body, media = context
    proposal = review(api, url, body)
    aid = api.get(proposal).json()["decisions"][0]["asset_id"]
    p = url.split("/")[-1]
    if field == "registry":
        with store.transaction(path, write=True) as db:
            db.execute("UPDATE assets SET metadata=json_set(metadata,'$.registry_version',2) WHERE id=?", (aid,))
    else:
        resolved = media.resolve(
            Scope("local", "w_demo", p), aid, "source" if field == "original_bytes" else "normalized"
        )
        if field in ("bytes", "original_bytes"):
            with resolved.path.open("r+b") as f:
                f.write(b"X")
        else:
            manifest = resolved.path.parent / "manifest.json"
            data = json.loads(manifest.read_text())
            if field == "master":
                data["normalized"]["sha256"] = "0" * 64
            else:
                data["original_sha256" if field == "original" else "derivative_identity"] = "0" * 64
            manifest.write_text(json.dumps(data))
    r = api.post(proposal + "/approve", json={}, headers=key(1))
    assert r.status_code == 409, r.text
    assert api.get(url + "/timeline").json()["revision"] == 1


def test_atomic_failure_and_discard(context, monkeypatch):
    api, path, url, body, _ = context
    proposal = review(api, url, body)
    orig = projects.append

    def fail(db, doc, actor, source):
        orig(db, doc, actor, source)
        raise projects.Problem(503, "TEST_INTERRUPTED")

    with monkeypatch.context() as m:
        m.setattr(projects, "append", fail)
        assert api.post(proposal + "/approve", json={}, headers=key(1)).status_code == 503
    assert api.get(url + "/timeline").json()["revision"] == 1
    assert api.delete(proposal, headers=key()).status_code == 200
    assert api.post(proposal + "/approve", json={}, headers=key(1)).status_code == 404


def test_discarded_review_never_rebinds_to_reused_key(context):
    api, _, url, body, _ = context
    k = key(1)
    first = api.post(url + "/first-cuts", headers=k, json=body).json()["proposal_id"]
    old = url + "/first-cuts/" + first
    assert api.delete(old, headers=key()).status_code == 200
    second = api.post(url + "/first-cuts", headers=k, json={**body, "preferences": {"duration_frames": 1}}).json()[
        "proposal_id"
    ]
    assert second != first
    assert api.post(old + "/approve", headers=key(1), json={}).status_code == 404
    assert api.get(url + "/timeline").json()["revision"] == 1


def test_preferred_hold_review_identity(context):
    api, _, url, body, _ = context
    headers = key(1)
    old = api.post(url + "/first-cuts", json=body, headers=headers)
    assert old.status_code == 200 and "preferred_hold_frames" not in old.json()["preferences"]
    options = dict(body["preferences"], preferred_hold_frames=24)
    selected = dict(body, preferences=options)
    assert api.post(url + "/first-cuts", json=selected, headers=headers).status_code == 409
    fresh = key(1)
    a = api.post(url + "/first-cuts", json=selected, headers=fresh)
    assert a.status_code == 200 and a.json()["preferences"]["preferred_hold_frames"] == 24
    assert api.post(url + "/first-cuts", json=selected, headers=fresh).json() == a.json()
    assert api.get(url + "/timeline").json()["revision"] == 1
