"""File-based project store: one folder per upload.

assets/projects/<id>/{refs,clips,music,proxies,work,out} + status.json, where <id> is
<date>_<time>_<first reference name>_<4 hex>, e.g. 2026-11-28_171204_my_reel_3f9a.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from .config import get_settings

OUT_FILES = {
    "style_profile": "style_profile.json",
    "clip_analysis": "clip_analysis.json",
    "edit_plan": "edit_plan.json",
    "voiceover": "voiceover.json",
}
SUBDIRS = ("refs", "clips", "music", "proxies", "work", "out")
_lock = threading.Lock()
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def job_dir(job_id: str) -> Path:
    if not _ID_RE.match(job_id):
        raise FileNotFoundError(job_id)
    return get_settings().jobs_path / job_id


def new_project_id(name_hint: str = "") -> str:
    """Readable, unique, sortable folder name for a new project."""
    slug = re.sub(r"[^A-Za-z0-9]+", "_", Path(name_hint).stem).strip("_").lower()[:24]
    parts = [datetime.now().strftime("%Y-%m-%d_%H%M%S"), slug, uuid.uuid4().hex[:4]]
    return "_".join(p for p in parts if p)


def new_job(name_hint: str = "") -> str:
    job_id = new_project_id(name_hint)
    d = job_dir(job_id)
    for sub in SUBDIRS:
        (d / sub).mkdir(parents=True, exist_ok=True)
    write_status(job_id, status="queued", created=time.time(), timings={}, warnings=[], error=None)
    return job_id


def exists(job_id: str) -> bool:
    try:
        return (job_dir(job_id) / "status.json").exists()
    except FileNotFoundError:
        return False


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def read_status(job_id: str) -> dict[str, Any]:
    return json.loads((job_dir(job_id) / "status.json").read_text())


def write_status(job_id: str, **fields: Any) -> dict[str, Any]:
    with _lock:
        path = job_dir(job_id) / "status.json"
        current = json.loads(path.read_text()) if path.exists() else {}
        current.update(fields)
        _atomic_write(path, json.dumps(current, indent=2))
        return current


def add_timing(job_id: str, step: str, seconds: float) -> None:
    with _lock:
        path = job_dir(job_id) / "status.json"
        current = json.loads(path.read_text())
        current.setdefault("timings", {})[step] = round(seconds, 2)
        _atomic_write(path, json.dumps(current, indent=2))


def add_warning(job_id: str, message: str) -> None:
    with _lock:
        path = job_dir(job_id) / "status.json"
        current = json.loads(path.read_text())
        current.setdefault("warnings", []).append(message)
        _atomic_write(path, json.dumps(current, indent=2))


def write_out(job_id: str, key: str, data: BaseModel | list | dict) -> Path:
    path = job_dir(job_id) / "out" / OUT_FILES[key]
    if isinstance(data, BaseModel):
        text = data.model_dump_json(indent=2, by_alias=True)
    elif isinstance(data, list) and data and isinstance(data[0], BaseModel):
        text = json.dumps([d.model_dump(mode="json", by_alias=True) for d in data], indent=2)
    else:
        text = json.dumps(data, indent=2)
    _atomic_write(path, text)
    return path


def read_out(job_id: str, key: str) -> Any | None:
    path = job_dir(job_id) / "out" / OUT_FILES[key]
    if not path.exists():
        return None
    return json.loads(path.read_text())


def list_media(job_id: str, sub: str) -> list[Path]:
    d = job_dir(job_id) / sub
    if not d.exists():
        return []
    return sorted(p for p in d.iterdir() if p.is_file() and not p.name.startswith("."))


def final_video(job_id: str) -> Path:
    """The rendered edit with music only (step 4)."""
    return job_dir(job_id) / "out" / "final.mp4"


def voiced_video(job_id: str) -> Path:
    """The same edit with the voiceover mixed in (step 5)."""
    return job_dir(job_id) / "out" / "final_voiced.mp4"


def safe_name(name: str, fallback: str) -> str:
    """Keep a readable filename but strip anything path-like or odd."""
    base = Path(name or "").name
    stem, ext = os.path.splitext(base)
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_")[:60] or fallback
    ext = re.sub(r"[^A-Za-z0-9.]", "", ext.lower())[:6]
    return f"{stem}{ext}"
