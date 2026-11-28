from fastapi.testclient import TestClient


def _files(media_dir, refs=("ref_a.mp4",), n_clips=5):
    files = [("refs", (r, (media_dir / r).read_bytes(), "video/mp4")) for r in refs]
    files += [("clips", (f"clip_{i:02d}.mp4", (media_dir / f"clip_{i:02d}.mp4").read_bytes(), "video/mp4"))
              for i in range(1, n_clips + 1)]
    return files


def test_full_mock_job(mock_env, media_dir):
    from cutback.api import app
    client = TestClient(app)
    r = client.post("/api/jobs", files=_files(media_dir))
    assert r.status_code == 200, r.text
    job_id = r.json()["job_id"]

    # TestClient runs background tasks before returning, so the job is finished.
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "done", job
    assert job["style_profile"]["per_reference"][0]["name"] == "ref_a.mp4"
    assert len(job["clip_analysis"]) == 5
    plan = job["edit_plan"]
    assert plan["planner"] == "mock" and plan["segments"][0]["reason"]
    assert plan["music"] == "loop_120.wav"
    assert {"learn", "analyze", "plan", "render"} <= set(job["timings"])

    v = client.get(job["video_url"], headers={"Range": "bytes=0-99"})
    assert v.status_code == 206 and len(v.content) == 100
    assert client.get(job["refs"][0]).status_code == 200

    # restyle reuses the clip analysis and skips step 2
    r2 = client.post(f"/api/jobs/{job_id}/restyle",
                     files=[("refs", ("ref_a.mp4", (media_dir / "ref_a.mp4").read_bytes(), "video/mp4"))])
    job2 = client.get(f"/api/jobs/{r2.json()['job_id']}").json()
    assert job2["status"] == "done" and job2["source_job"] == job_id
    assert "analyze" not in job2["timings"]


def test_upload_validation(mock_env, media_dir):
    from cutback.api import app
    client = TestClient(app)
    r = client.post("/api/jobs", files=_files(media_dir, n_clips=2))
    assert r.status_code == 400 and "raw clips" in r.json()["detail"]
    bad = _files(media_dir)
    bad[1] = ("clips", ("notes.txt", b"hi", "text/plain"))
    assert client.post("/api/jobs", files=bad).status_code == 400
    assert client.get("/api/jobs/doesnotexist").status_code == 404
    assert client.get("/api/jobs/..%2F..%2Fetc").status_code == 404


def test_health(mock_env):
    from cutback.api import app
    h = TestClient(app).get("/api/health").json()
    assert h["ffmpeg"] and h["mock"]
