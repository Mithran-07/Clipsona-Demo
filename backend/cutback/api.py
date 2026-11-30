"""FastAPI app: uploads, job status, results and video streaming."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Literal

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import jobs
from .config import ROOT, ffmpeg_available, get_settings
from .media import AUDIO_EXTS, VIDEO_EXTS
from .pipeline.runner import run_job
from .schemas import JobCreated, JobView

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
app = FastAPI(title="Cutback API", version="0.1.0")
CHUNK = 1024 * 1024


# This entry point selects the legacy local profile. V2 never imports this app.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.middleware("http")
async def local_legacy_only(request, call_next):
    # testclient is Starlette's in-process transport, not a network address.
    if not request.client or request.client.host not in ("127.0.0.1", "::1", "testclient"):
        return JSONResponse({"detail": "Local legacy profile only"}, status_code=403)
    return await call_next(request)


def _save_uploads(job_id: str, files: list[UploadFile], sub: str, exts: set[str], prefix: str) -> list[str]:
    s = get_settings()
    limit = s.max_upload_mb * CHUNK
    names: list[str] = []
    for i, f in enumerate(files, start=1):
        name = jobs.safe_name(f.filename or "", f"{prefix}_{i:02d}")
        if Path(name).suffix.lower() not in exts:
            raise HTTPException(400, f"{f.filename}: unsupported file type (allowed: {', '.join(sorted(exts))})")
        if name in names:
            name = f"{Path(name).stem}_{i}{Path(name).suffix}"
        dst = jobs.job_dir(job_id) / sub / name
        size = 0
        with dst.open("wb") as out:
            while chunk := f.file.read(CHUNK):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"{f.filename} is larger than {s.max_upload_mb} MB")
                out.write(chunk)
        names.append(name)
    return names


def _check_count(files: list[UploadFile], lo: int, hi: int, what: str) -> None:
    if not lo <= len(files) <= hi:
        raise HTTPException(400, f"Upload {lo}-{hi} {what} (got {len(files)})")


def _new_job_or_cleanup(fn, name_hint: str = ""):
    job_id = jobs.new_job(name_hint)
    try:
        fn(job_id)
    except Exception:
        shutil.rmtree(jobs.job_dir(job_id), ignore_errors=True)
        raise
    return job_id


@app.post("/api/jobs", response_model=JobCreated)
def create_job(background: BackgroundTasks,
               refs: list[UploadFile] = File(..., description="1-3 reference reels"),
               clips: list[UploadFile] = File(..., description="5-10 raw clips"),
               music: UploadFile | None = File(None, description="optional music track")):
    s = get_settings()
    _check_count(refs, s.min_refs, s.max_refs, "reference reels")
    _check_count(clips, s.min_clips, s.max_clips, "raw clips")

    def save(job_id: str) -> None:
        _save_uploads(job_id, refs, "refs", VIDEO_EXTS, "ref")
        _save_uploads(job_id, clips, "clips", VIDEO_EXTS, "clip")
        if music is not None and music.filename:
            _save_uploads(job_id, [music], "music", AUDIO_EXTS, "music")

    job_id = _new_job_or_cleanup(save, refs[0].filename or "")
    background.add_task(run_job, job_id)
    return JobCreated(job_id=job_id)


@app.post("/api/jobs/{job_id}/restyle", response_model=JobCreated)
def restyle_job(job_id: str, background: BackgroundTasks,
                refs: list[UploadFile] = File(..., description="1-3 new reference reels")):
    """Same raw clips, different reference style. Reuses the clip analysis (skips step 2)."""
    s = get_settings()
    src = _require(job_id)
    if jobs.read_out(job_id, "clip_analysis") is None:
        raise HTTPException(409, "Source job has no clip analysis yet")
    _check_count(refs, s.min_refs, s.max_refs, "reference reels")

    def save(new_id: str) -> None:
        for p in jobs.list_media(job_id, "clips"):
            shutil.copy2(p, jobs.job_dir(new_id) / "clips" / p.name)
        for p in jobs.list_media(job_id, "proxies"):
            shutil.copy2(p, jobs.job_dir(new_id) / "proxies" / p.name)
        shutil.copy2(src / "out" / jobs.OUT_FILES["clip_analysis"], jobs.job_dir(new_id) / "out")
        _save_uploads(new_id, refs, "refs", VIDEO_EXTS, "ref")
        jobs.write_status(new_id, source_job=job_id)

    new_id = _new_job_or_cleanup(save, f"restyle_{refs[0].filename or ''}")
    background.add_task(run_job, new_id, True)
    return JobCreated(job_id=new_id)


def _require(job_id: str) -> Path:
    if not jobs.exists(job_id):
        raise HTTPException(404, "Job not found")
    return jobs.job_dir(job_id)


@app.get("/api/jobs/{job_id}", response_model=JobView, response_model_by_alias=True)
def get_job(job_id: str):
    _require(job_id)
    st = jobs.read_status(job_id)
    done = jobs.final_video(job_id).exists() and st.get("status") == "done"
    voiced = done and jobs.voiced_video(job_id).exists()
    return JobView(
        job_id=job_id,
        status=st.get("status", "queued"),
        error=st.get("error"),
        warnings=st.get("warnings", []),
        source_job=st.get("source_job"),
        timings=st.get("timings", {}),
        refs=[f"/api/jobs/{job_id}/refs/{p.name}" for p in jobs.list_media(job_id, "refs")],
        clips=[p.name for p in jobs.list_media(job_id, "clips")],
        style_profile=jobs.read_out(job_id, "style_profile"),
        clip_analysis=jobs.read_out(job_id, "clip_analysis"),
        edit_plan=jobs.read_out(job_id, "edit_plan"),
        voiceover=jobs.read_out(job_id, "voiceover"),
        video_url=f"/api/jobs/{job_id}/video" if done else None,
        voiced_video_url=f"/api/jobs/{job_id}/video?track=voice" if voiced else None,
        music_video_url=f"/api/jobs/{job_id}/video?track=music" if done else None,
    )


@app.get("/api/jobs/{job_id}/video")
def get_video(job_id: str, track: Literal["auto", "voice", "music"] = "auto"):
    """The finished reel. auto = with voiceover when there is one; music = without it."""
    _require(job_id)
    voiced, plain = jobs.voiced_video(job_id), jobs.final_video(job_id)
    if track == "voice":
        path, suffix = voiced, "_voiceover"
    elif track == "music":
        path, suffix = plain, ""
    else:
        path, suffix = (voiced, "_voiceover") if voiced.exists() else (plain, "")
    if not path.exists():
        raise HTTPException(404, "Video not rendered yet")
    return FileResponse(path, media_type="video/mp4", filename=f"cutback_{job_id}{suffix}.mp4",
                        content_disposition_type="inline")


@app.get("/api/jobs/{job_id}/{kind}/{name}")
def get_media(job_id: str, kind: str, name: str):
    _require(job_id)
    if kind not in ("refs", "clips"):
        raise HTTPException(404, "Not found")
    match = next((p for p in jobs.list_media(job_id, kind) if p.name == name), None)
    if match is None:
        raise HTTPException(404, "File not found")
    return FileResponse(match, media_type="video/mp4")


@app.get("/api/demo")
def demo_job():
    """The cached stage-demo job, or null. Save one with: make save-demo JOB=<id>"""
    s = get_settings()
    ok = bool(s.demo_job_id) and jobs.exists(s.demo_job_id)
    return {"job_id": s.demo_job_id if ok else None}


@app.get("/api/health")
def health():
    s = get_settings()
    return {
        "ok": ffmpeg_available(),
        "ffmpeg": ffmpeg_available(),
        "gemini_key": bool(s.gemini_api_key),
        "sarvam_key": bool(s.sarvam_api_key),
        "voice": s.sarvam_speaker,
        "mock": s.cutback_mock,
        "model": s.gemini_model,
        "planner_model": s.planner_model,
    }


# Serve the built dashboard (npm run build) from the same port for the stage demo.
_dist = ROOT / "frontend" / "dist"
if _dist.exists():
    app.mount("/", StaticFiles(directory=_dist, html=True), name="web")
