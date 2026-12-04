import time

import pytest
from test_platform_v2 import BASE, client, key

import cp1b_fixtures
import cp3a_fixtures
from cutback.v2 import projects, store
from cutback.v2.analysis import contracts as c
from cutback.v2.analysis.pipeline import analyze, fingerprint, inventory
from cutback.v2.analysis.providers import FixtureProvider, ProviderError
from cutback.v2.api import create_app
from cutback.v2.assets.service import Scope


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    root = tmp_path_factory.mktemp("analysis")
    paths = cp1b_fixtures.generate(root / "inputs")
    cp3a_fixtures.generate(root / "inputs")
    path = root / "state.db"
    app = create_app(path)
    with client(app) as api:
        api.headers["X-CSRF-Token"] = api.post("/api/v2/session", json={"code": store.pairing_code(path)}).json()[
            "csrf_token"
        ]
        p = api.post(BASE, json={"name": "Measurements"}, headers=key()).json()["id"]
        scope = Scope("local", "w_demo", p)
        refs = {}
        for name in ["rapid", "slow", "a", "a-copy", "short", "vfr", "one", "aligned", "pulse"]:
            file = (
                paths["a"]
                if name == "a-copy"
                else paths.get(
                    name,
                    root / "inputs" / (name + (".wav" if name == "pulse" else ".mov" if name == "aligned" else ".mp4")),
                )
            )
            with file.open("rb") as f:
                refs[name] = app.state.media.ingest(
                    scope, f, file.name, "music" if name == "pulse" else "video", rights_confirmed=True
                ).id
        yield path, api, app.state.media, scope, refs


def complete(api, url, job):
    timeout = time.monotonic() + 130
    while time.monotonic() < timeout:
        state = api.get(url + "/" + job).json()
        if state["state"] in ("completed", "failed"):
            return state
        time.sleep(0.12)
    pytest.fail("job did not reach a terminal state")


def test_end_to_end_cache_and_contract(demo):
    path, api, media, scope, a = demo
    root = f"{BASE}/{scope.project}"
    url = root + "/analyses"
    body = dict(
        references=[a["rapid"], a["slow"]],
        sources=[a["short"], a["vfr"], a["a"], a["a-copy"]],
        music=a["pulse"],
        rights_confirmed=True,
        semantic_provider="fixture",
        speech_provider="fixture",
    )
    h = key()
    r = api.post(url, json=body, headers=h)
    assert r.status_code == 202, r.text
    j = r.json()["id"]
    assert api.post(url, json=body, headers=h).json()["id"] == j
    state = complete(api, url, j)
    assert state["state"] == "completed", state
    bundle = c.AnalysisBundle.model_validate(api.get(url + "/" + j + "/bundle").json())
    assert bundle.profile.references[0].pacing.durations == [6] * 10
    assert bundle.profile.references[1].pacing.durations == [30] * 2
    assert bundle.profile.pacing.cuts_per_10s == 25 and bundle.profile.median_spread_frames == 24
    assert bundle.profile.disagreements and bundle.profile.unknown
    assert bundle.music.tempo_bpm == pytest.approx(120, abs=1)
    assert bundle.music.beat_frames == [8, 23, 38, 53, 68, 83, 98, 113]
    short, vfr, first, copy = bundle.sources
    assert short.metadata.frame_count == 6 and len(short.candidates) == 1 and short.transcript is None
    assert vfr.metadata.frame_count == 12
    assert first.exact_duplicate_sources == [copy.metadata.id]
    assert first.transcript.origin == "mocked" and first.candidates[0].speech_segments == [0]
    assert first.candidates[0].semantic[0].origin == "mocked"
    assert bundle.candidate(short.metadata.id, short.candidates[0].id) == short.candidates[0]
    with pytest.raises(ValueError):
        bundle.candidate(a["rapid"], short.candidates[0].id)
    assert api.get(url + "/" + j + "/profile").json() == bundle.profile.model_dump()
    assert api.get(url + "/" + j + "/sources/" + a["rapid"]).status_code == 404
    assert api.get(url + "/" + j + "/sources/" + a["short"]).json() == short.model_dump()
    assert api.post(url, json=body, headers=key()).json()["id"] == j
    assert api.post(url, json={**body, "scene_threshold": 55}, headers=h).status_code == 409
    updated = api.post(url, json={**body, "scene_threshold": 55}, headers=key()).json()["id"]
    assert updated != j and complete(api, url, updated)["state"] == "completed"
    again = c.AnalysisBundle.model_validate(api.get(url + "/" + updated + "/bundle").json())
    assert again.sources[0].candidates[0].id == short.candidates[0].id and again.bundle_id != bundle.bundle_id
    assert api.get(root + "/timeline").json()["revision"] == 1
    for invalid in [{"src_out": 7, "duration_frames": 7}, {"src_in": 6}, {"asset_id": a["rapid"]}]:
        bad = short.model_dump()
        bad["candidates"][0].update(invalid)
        with pytest.raises(ValueError):
            c.MediaIntelligenceRecord.model_validate(bad)
    with client(create_app(path)) as reopened:
        reopened.cookies.update(api.cookies)
        assert reopened.get(url + "/" + j + "/bundle").json() == bundle.model_dump()


def test_access_and_role_guards(demo):
    path, api, media, scope, a = demo
    url = f"{BASE}/{scope.project}/analyses"
    body = dict(references=[a["rapid"]], sources=[a["short"]], rights_confirmed=True)
    alias = api.post(url, json={**body, "references": [a["a"]], "sources": [a["a-copy"]]}, headers=key())
    assert alias.status_code == 422 and alias.json()["error"]["code"] == "REFERENCE_SELECTED_AS_SOURCE"
    other = api.post(BASE, json={"name": "Other"}, headers=key()).json()["id"]
    other_url = f"{BASE}/{other}/analyses"
    assert api.post(other_url, json=body, headers=key()).status_code == 404
    j = api.get(url).json()["items"]
    for suffix in ["", "/bundle", "/profile", "/sources/" + a["short"]]:
        assert api.get(other_url + "/" + (j[0]["id"] if j else "absent") + suffix).status_code == 404
    assert api.post(url.replace("w_demo", "other"), json=body, headers=key()).status_code == 404
    assert api.post(url, json=body, headers={**key(), "X-CSRF-Token": "bad"}).status_code == 403
    assert api.post(url, json={**body, "music": a["slow"]}, headers=key()).status_code == 422
    assert api.post(url, json={**body, "sources": [a["rapid"]]}, headers=key()).status_code == 422
    with client(create_app(path)) as guest:
        assert guest.get(url).status_code == 401 and guest.post(url, json=body, headers=key()).status_code == 401


def test_optional_failure_is_distinct(demo):
    path, api, media, scope, a = demo

    class Unavailable(FixtureProvider):
        def describe(self, request, budget):
            raise ProviderError("timeout")

    inputs = c.Selection(
        references=[a["slow"]], sources=[a["short"]], rights_confirmed=True, semantic_provider="fixture"
    )
    result = analyze(
        path,
        scope,
        inputs,
        fingerprint(scope, inputs, inventory(media, scope, inputs)),
        lambda s: None,
        provider=Unavailable(),
    )
    assert result.sources[0].warnings and "timeout" in result.warnings[0]
    assert result.sources[0].candidates[0].semantic == [] and result.sources[0].candidates[0].duration_frames == 6


def test_failure_leaves_no_cache_and_can_retry(demo):
    path, api, media, scope, a = demo
    url = f"{BASE}/{scope.project}/analyses"
    body = dict(references=[a["rapid"]], sources=[a["short"]], rights_confirmed=True)
    file = media.resolve(scope, a["rapid"], "normalized").path
    content = file.read_bytes()
    try:
        file.write_bytes(content[:-1] + bytes([content[-1] ^ 1]))
        j = api.post(url, json=body, headers=key()).json()["id"]
        assert complete(api, url, j)["error_code"] == "ANALYSIS_MASTER_MISMATCH"
        assert api.get(url + "/" + j + "/bundle").status_code == 409
    finally:
        file.write_bytes(content)
    next_id = api.post(url, json=body, headers=key()).json()["id"]
    assert next_id != j and complete(api, url, next_id)["state"] == "completed"
    with store.transaction(path) as db:
        assert projects.project_row(db, scope.workspace, scope.project)["head"] == 1


def test_four_aligned_cuts_and_one_frame_master(demo):
    path, api, media, scope, a = demo
    inputs = c.Selection(references=[a["aligned"]], sources=[a["one"]], rights_confirmed=True)
    bundle = analyze(
        path, scope, inputs, fingerprint(scope, inputs, inventory(media, scope, inputs)), lambda stage: None
    )
    r = bundle.profile.references[0]
    assert r.boundaries == [0, 8, 23, 38, 53] and r.cuts_near_beats == 4
    assert r.rhythm.tempo_bpm == pytest.approx(120, abs=1)
    assert [(s.src_in, s.src_out) for s in bundle.sources[0].candidates] == [(0, 1)]
