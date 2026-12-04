from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from test_platform_v2 import client, key

from cutback.v2 import projects, store
from cutback.v2.api import create_app
from cutback.v2.assistant import http
from cutback.v2.assistant.intents import FixtureProvider, RequestBody, interpret
from cutback.v2.projects import Problem

pytest_plugins = ["test_platform_v2"]


def body(text="Mute this clip", kind="clip", identifier="seg_1", revision=2):
    return {"base_revision": revision, "instruction": text, "target": {"kind": kind, "id": identifier}}


@pytest.mark.parametrize(
    "text,kind,expected",
    [
        ("Mute this clip.", "clip", ("mute", True)),
        ("Please unmute the selected clip", "clip", ("mute", False)),
        ("Set this clip volume to 50%", "clip", ("volume", 500)),
        ("Change the volume of this clip to 100 percent", "clip", ("volume", 1000)),
        ("Set background music volume to 20%", "music", ("volume", 200)),
        ("Mute background music", "music", ("mute", True)),
        ("Unmute the music lane", "music", ("mute", False)),
        ("Set selected music gain to 0%", "music", ("volume", 0)),
        ("Shorten this clip by 0.5 seconds", "clip", ("trim", "end", 15)),
        ("Remove one second from the beginning of this clip", "clip", ("trim", "beginning", 30)),
        ("Remove five frames from the end of this clip", "clip", ("trim", "end", 5)),
        ("Trim this clip by 0.05 seconds", "clip", ("trim", "end", 2)),
        ('Update the selected caption to "New Collection"', "caption", ("caption_text", "New Collection")),
        ("Change this caption to “Cafe\u0301”", "caption", ("caption_text", "Café")),
    ],
)
def test_grammar(text, kind, expected):
    req = RequestBody.model_validate(body(text, kind))
    parsed, origin = interpret(req)
    assert tuple(parsed.operation.model_dump().values()) == expected and origin == "deterministic"
    assert interpret(req, FixtureProvider(parsed.model_dump())) == (parsed, "mocked")


@pytest.mark.parametrize(
    "text",
    [
        "Make it better",
        "Fix the whole video",
        "Make this cinematic",
        "Remove the bad parts",
        "Set this clip volume to -1%",
        "Set this clip volume to 101%",
        "Set this clip volume to 12.345%",
        "Shorten this clip by 0 seconds",
        "Shorten this clip by -2 frames",
        "Trim this clip by 1.5 frames",
        "Trim this clip by 0.001 seconds",
        "Shorten this clip by 900 frames",
        'Change this caption to "   "',
        "Mute this clip and delete the rest",
        "/tmp/media",
        '[{"op":"remove"}]',
        "Run a shell command",
    ],
)
def test_unsupported(text):
    with pytest.raises(Problem):
        interpret(RequestBody.model_validate(body(text)))


@pytest.mark.parametrize(
    "change",
    [
        {"origin": "gemini"},
        {"commands": [{"type": "DeleteClip", "id": "seg_1"}]},
        {"target": {"kind": "clip", "id": "foreign"}},
        {"operation": {"type": "transition", "effect": "wipe"}},
        {"operation": {"type": "mute", "mute": False}},
        {"operation": {"type": "run", "path": "/tmp/movie"}},
        {"operation": {"type": "patch", "ops": []}},
        {"operation": {"type": "volume", "gain_milli": -22}},
    ],
)
def test_invalid_provider(change):
    req = RequestBody.model_validate(body())
    parsed, _ = interpret(req)
    with pytest.raises(Problem):
        interpret(req, FixtureProvider({**parsed.model_dump(), **change}))


@pytest.fixture
def saved(project):
    path, c, url, doc = project
    doc["captions"] += [{**doc["captions"][0], "id": "tail", "start": 30, "end": 36}]
    r = c.put(url + "/timeline", headers=key(1), json=doc)
    assert r.status_code == 200, r.text
    return path, c, url, r.json()


def propose(c, url, request=None, headers=None):
    req = body() if request is None else request
    return c.post(url + "/assistant/proposals", headers=headers or key(req["base_revision"]), json=req)


def review(c, url, request=None):
    r = propose(c, url, request)
    assert r.status_code == 200, r.text
    return url + "/assistant/proposals/" + r.json()["proposal_id"], r.json()


def test_clip_scope_and_review_discard(saved):
    _, c, url, doc = saved
    h = key(2)
    draft = propose(c, url, headers=h).json()
    assert propose(c, url, headers=h).json() == draft
    assert propose(c, url, body("Unmute this clip"), h).status_code == 409
    u = url + "/assistant/proposals/" + draft["proposal_id"]
    assert c.get(u).json() == draft
    assert draft["commands"] == [{"type": "SetClipMute", "id": "seg_1", "mute": True}]
    assert draft["diff"]["clip_audio"] == {
        "seg_1": {"before": {"gain_milli": 1000, "mute": False}, "after": {"gain_milli": 1000, "mute": True}}
    }
    assert c.get(url + "/timeline").json() == doc
    for _ in range(2):
        assert c.delete(u, headers=key()).status_code == 200
    assert c.post(u + "/approve", headers=key(2), json={}).status_code == 404
    assert c.get(url + "/timeline").json() == doc
    regenerated = propose(c, url, headers=h)
    assert regenerated.json()["proposal_id"] != draft["proposal_id"]


@pytest.mark.parametrize("frames,tail_end", [(5, 31), (1, 35)])
def test_trim_ripple_and_clip_disclosure(saved, frames, tail_end):
    _, c, url, original = saved
    u, r = review(c, url, body(f"Shorten this clip by {frames} frames"))
    assert r["warnings"] and r["commands"][0]["src_out"] == 6 - frames
    assert set(r["diff"]["positions"]) == {"seg_1", "seg_2"}
    assert list(r["diff"]["captions"]) == ["tail"]
    after = c.post(u + "/approve", headers=key(2), json={}).json()
    assert after["revision"] == 3 and after["captions"][1]["end"] == tail_end
    assert original["captions"][0] == after["captions"][0]
    for old, new in zip(original["sequence"], after["sequence"], strict=True):
        assert old["audio"] == new["audio"] and old["asset_id"] == new["asset_id"]
    assert after["sequence"][1]["src_in"] == 15 and after["sequence"][1]["src_out"] == 45


def test_trim_removed_cue_and_invalid_amount(saved):
    _, c, url, original = saved
    assert propose(c, url, body("Trim this clip by 6 frames")).status_code == 422
    _, r = review(c, url, body("Remove 8 frames from the beginning of this clip", identifier="seg_2"))
    assert r["diff"]["captions"]["tail"]["after"] is None and r["warnings"]
    assert c.get(url + "/timeline").json() == original


def test_invalid_target_and_unsupported(saved):
    _, c, url, original = saved
    for req, code in [
        ({**body(), "target": None}, "SELECT_TARGET"),
        (body(kind="caption"), "SELECT_TARGET"),
        (body(identifier="deleted"), "TARGET_NOT_FOUND"),
        (body("Mute background music", "music", "missing"), "TARGET_NOT_FOUND"),
        (body("Make this cinematic"), "CLARIFY_INSTRUCTION"),
        (body("Unmute this clip"), "NO_CHANGE"),
    ]:
        r = propose(c, url, req)
        assert r.status_code == 422 and r.json()["error"]["code"] == code, r.text
    assert c.get(url + "/timeline").json() == original


def test_restart_retries_stale_and_guarded_restore(saved):
    path, c, url, doc = saved
    endpoint, r = review(c, url)
    u = endpoint + "/approve"
    headers = key(2)
    committed = c.post(u, headers=headers, json={}).json()
    assert committed["revision"] == 3 and committed["sequence"][0]["audio"]["mute"]
    assert c.post(u, headers=key(2), json={}).status_code == 412
    assert propose(c, url).status_code == 412
    restored = c.post(url + "/versions/2/restore", headers=key(3), json={}).json()
    assert restored["revision"] == 4 and restored["sequence"] == doc["sequence"]
    late = c.post(url + "/versions/2/restore", headers=key(3), json={})
    assert late.status_code == 412 and c.get(url + "/timeline").json() == restored
    with client(create_app(path)) as restarted:
        restarted.cookies.update(c.cookies)
        restarted.headers["X-CSRF-Token"] = c.headers["X-CSRF-Token"]
        assert restarted.get(endpoint).status_code == 404
        assert restarted.post(u, headers=headers, json={}).json() == committed
        assert restarted.post(u, headers=key(2), json={}).status_code == 404
        assert restarted.get(url + "/versions/3").json() == committed


def test_expiry_and_capacity(saved, monkeypatch):
    _, c, url, doc = saved
    monkeypatch.setattr(http, "TTL", 0)
    expired, _ = review(c, url)
    assert c.get(expired).status_code == 404
    assert c.post(expired + "/approve", headers=key(2), json={}).status_code == 404
    monkeypatch.setattr(http, "TTL", 600)
    monkeypatch.setattr(http, "CAPACITY", 1)
    review(c, url)
    assert propose(c, url).status_code == 429
    assert c.get(url + "/timeline").json() == doc


def test_atomicity_and_competing_approvals(saved, monkeypatch):
    _, c, url, doc = saved
    first, _ = review(c, url)
    second, _ = review(c, url, body('Update the selected caption to "Later"', "caption", "cap_1"))
    append = projects.append

    def interrupted(*args):
        append(*args)
        raise Problem(503, "TEST_FAILURE")

    with monkeypatch.context() as m:
        m.setattr(projects, "append", interrupted)
        assert c.post(first + "/approve", headers=key(2), json={}).status_code == 503
    assert c.get(url + "/timeline").json() == doc
    with ThreadPoolExecutor(2) as pool:
        statuses = list(
            pool.map(lambda u: c.post(u + "/approve", headers=key(2), json={}).status_code, [first, second])
        )
    assert sorted(statuses) == [200, 412]
    assert len(c.get(url + "/versions").json()["items"]) == 3


def test_auth_scope_and_intake(saved):
    path, c, url, doc = saved
    u, _ = review(c, url)
    with client(create_app(path)) as guest:
        assert guest.get(u).status_code == 401
    project = url.rsplit("/", 1)[1]
    for location in [url.replace("w_demo", "foreign"), url.replace(project, uuid4().hex)]:
        assert propose(c, location).status_code == 404
    assert propose(c, url, headers=key()).status_code == 428
    assert propose(c, url, headers={**key(2), "If-Match": 'W/"rev-2"'}).status_code == 412
    assert propose(c, url, headers={**key(2), "Origin": "https://foreign.invalid"}).status_code == 403
    assert propose(c, url, headers={**key(2), "X-CSRF-Token": "bad"}).status_code == 403
    assert propose(c, url, {**body(), "origin": "mocked"}).status_code == 422
    assert propose(c, url, {**body(), "instruction": "x" * 5000}).status_code == 413
    assert c.post(u + "/approve", headers=key(2), json={"commands": []}).status_code == 422
    with store.transaction(path, write=True) as db:
        db.execute("UPDATE memberships SET role='viewer'")
    assert c.get(u).status_code == 403 and c.post(u + "/approve", headers=key(2), json={}).status_code == 403
    assert c.get(url + "/timeline").json() == doc


@pytest.mark.parametrize("field", ["range", "audio", "caption", "identity", "position", "asset"])
def test_post_evaluation_scope_guard(saved, monkeypatch, field):
    from cutback.v2 import edit_transactions

    _, c, url, doc = saved
    evaluate = edit_transactions.evaluate

    def corrupted(*args, **kwargs):
        value = evaluate(*args, **kwargs)
        if field == "range":
            value.sequence[1].src_in += 1
        if field == "audio":
            value.sequence[1].audio.gain_milli = 0
        if field == "caption":
            value.captions[0].text = "unrelated"
        if field == "identity":
            value.sequence.reverse()
        if field == "position":
            value.sequence[1].start += 1
        if field == "asset":
            value.assets[0].label = "changed"
        return value

    u, _ = review(c, url)
    monkeypatch.setattr(edit_transactions, "evaluate", corrupted)
    for r in [propose(c, url), c.post(u + "/approve", headers=key(2), json={})]:
        assert r.status_code == 422 and r.json()["error"]["code"] == "ASSISTANT_SCOPE_VIOLATION"
    assert c.get(url + "/timeline").json() == doc


def test_other_editor_and_project_cannot_access_review(saved):
    from cutback.v2.access import COOKIE

    path, api, url, doc = saved
    u, draft = review(api, url)
    token = uuid4().hex
    with store.transaction(path, write=True) as db:
        db.execute("INSERT INTO users VALUES('second', 'Second editor')")
        db.execute("INSERT INTO memberships VALUES('w_demo', 'second', 'editor')")
        db.execute("INSERT INTO sessions VALUES(?, 'second', 4000000000)", (store.digest(token),))
    # Same app instance and live review, with a different authenticated workspace editor.
    original = api.cookies[COOKIE]
    api.cookies.clear()
    api.cookies.set(COOKIE, token)
    csrf = api.headers["X-CSRF-Token"]
    api.headers["X-CSRF-Token"] = store.digest("csrf:" + token)
    assert api.get(u).status_code == 404
    assert api.post(u + "/approve", json={}, headers=key(2)).status_code == 404
    assert api.delete(u, headers=key()).status_code == 200
    api.cookies.clear()
    api.cookies.set(COOKIE, original)
    api.headers["X-CSRF-Token"] = csrf
    other = api.post(url.rsplit("/", 1)[0], json={"name": "Other"}, headers=key()).json()["id"]
    other_url = u.replace(doc["project_id"], other)
    assert api.get(other_url).status_code == 404
    assert api.post(other_url + "/approve", json={}, headers=key(1)).status_code == 404
    assert api.get(u).json() == draft and api.get(url + "/timeline").json() == doc
