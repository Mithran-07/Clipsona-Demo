"""Single private local media worker. The HTTP adapter supplies authenticated scope."""

import fcntl
import hashlib
import json
import os
import re
import shutil
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import BinaryIO, Literal, Protocol
from uuid import uuid4

from .. import projects, store
from ..projects import Problem
from ..timeline import MediaRef
from .conform import prepare
from .probe import MIB, Limits

OWNED = "cutback-media-v1"
Variant = Literal["source", "normalized", "proxy"]


@dataclass(frozen=True)
class Scope:
    """Trusted server context. actor comes from actor_for(), never from HTTP JSON."""

    actor: str
    workspace: str
    project: str


@dataclass(frozen=True)
class Resolved:
    path: Path  # private, server-side only
    mime: str
    size: int


def sync_directory(path: Path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def authorize(db, scope: Scope, write=False):
    row = db.execute(
        "SELECT role FROM memberships WHERE workspace_id=? AND user_id=?", (scope.workspace, scope.actor)
    ).fetchone()
    if not row:
        raise Problem(404, "NOT_FOUND")
    if write and row[0] not in ("owner", "editor"):
        raise Problem(403, "EDITOR_REQUIRED")
    projects.project_row(db, scope.workspace, scope.project)


def variants(kind, original):
    container = original["container"]
    original_mime = ("video/mp4" if kind == "video" else "audio/mp4") if "mov" in container else "audio/wav"
    if (original.get("major_brand") or "").strip() == "qt":
        original_mime = "video/quicktime" if kind == "video" else "audio/quicktime"
    return {
        "source": ("original", original_mime),
        "normalized": ("master.mp4", "video/mp4") if kind == "video" else ("master.wav", "audio/wav"),
        "proxy": ("preview.mp4", "video/mp4") if kind == "video" else ("preview.m4a", "audio/mp4"),
    }


class PublicationReceipt(Protocol):
    """Both callbacks execute under the private media worker lock."""

    def replay(self, db: sqlite3.Connection, sha: str) -> MediaRef | None: ...
    def record(self, db: sqlite3.Connection, sha: str, ref: MediaRef) -> None: ...


class MediaService:
    def __init__(self, database: Path, limits: Limits = Limits()):
        self.database = database
        self.root = database.with_name(database.name + ".media")
        self.root.mkdir(mode=0o700, exist_ok=True)
        self.limits = limits

    @contextmanager
    def _worker(self) -> Iterator[None]:
        # One worker per DB across processes. Crash releases the OS lock.
        with (self.root / "worker.lock").open("ab") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise Problem(429, "MEDIA_WORKER_BUSY") from exc
            yield

    def _check_quota(self, db, scope, extra):
        rows = db.execute("SELECT project_id,storage_key FROM assets WHERE workspace_id=?", (scope.workspace,))
        project = workspace = count = 0
        for owner, key in rows:
            folder = self.root / key
            size = sum(f.stat().st_size for f in folder.iterdir() if f.is_file()) if folder.is_dir() else 0
            workspace += size
            if owner == scope.project:
                count += 1
                project += size
        if (
            count >= self.limits.max_assets
            or project + extra > self.limits.project_bytes
            or workspace + extra > self.limits.workspace_bytes
        ):
            raise Problem(413, "MEDIA_QUOTA")

    def _write(self, stream: BinaryIO, directory):
        digest = hashlib.sha256()
        total = 0
        with (directory / "original").open("xb") as out:
            while chunk := stream.read(MIB):
                total += len(chunk)
                if total > self.limits.file_bytes:
                    raise Problem(413, "FILE_LIMIT")
                out.write(chunk)
                digest.update(chunk)
        if total == 0:
            raise Problem(422, "EMPTY_MEDIA")
        return total, digest.hexdigest()

    def ingest(
        self,
        scope: Scope,
        stream: BinaryIO,
        label: str,
        kind: Literal["video", "music"],
        *,
        rights_confirmed: bool,
        receipt: PublicationReceipt | None = None,
    ) -> MediaRef:
        try:
            return self._ingest(scope, stream, label, kind, rights_confirmed, receipt)
        except (OSError, sqlite3.DatabaseError):
            raise Problem(503, "MEDIA_STORAGE_UNAVAILABLE") from None

    def _ingest(self, scope, stream, label, kind, rights_confirmed, receipt):
        with store.transaction(self.database) as db:
            authorize(db, scope, write=True)
        if rights_confirmed is not True:
            raise Problem(422, "MEDIA_RIGHTS_REQUIRED")
        if kind not in ("video", "music") or not label.strip() or len(label) > 255 or any(ord(c) < 32 for c in label):
            raise Problem(422, "INVALID_MEDIA_DESCRIPTION")
        with self._worker():
            limits = self.limits
            if (
                shutil.disk_usage(self.root).free
                < limits.file_bytes + limits.master_bytes + limits.preview_bytes + limits.disk_reserve
            ):
                raise Problem(507, "MEDIA_DISK_LOW")
            asset_id = uuid4().hex
            stage = self.root / ("stage-" + asset_id)
            stage.mkdir(mode=0o700)
            published = None
            try:
                (stage / "owner").write_text(OWNED)
                size, sha = self._write(stream, stage)
                with store.transaction(self.database) as db:
                    authorize(db, scope, write=True)
                    if receipt is not None:
                        previous = receipt.replay(db, sha)
                        if previous is not None:
                            return previous
                    self._check_quota(db, scope, size)
                try:
                    manifest, count = prepare(stage, kind, limits)
                except (ValueError, KeyError, ZeroDivisionError, IndexError, TypeError) as exc:
                    raise Problem(422, "INVALID_MEDIA_METADATA") from exc
                video = manifest["normalized"]["video"] or {}
                ref = MediaRef(
                    id=asset_id,
                    label=label,
                    kind=kind,
                    registry_version=1,
                    frame_count=count,
                    width=video.get("width"),
                    height=video.get("height"),
                    has_audio=bool(manifest["original"]["audio"]),
                )
                manifest.update(
                    asset_id=asset_id,
                    workspace_id=scope.workspace,
                    project_id=scope.project,
                    original_bytes=size,
                    original_sha256=sha,
                    rights_confirmed=True,
                )
                # Identity includes scoped asset, content, transform settings and encoder build.
                manifest["derivative_identity"] = store.digest(
                    store.canonical(
                        [
                            scope.workspace,
                            asset_id,
                            sha,
                            manifest["transform"],
                            manifest["ffmpeg"],
                            manifest["commands"],
                        ]
                    )
                )
                names = variants(kind, manifest["original"])
                for variant, section in (("normalized", "normalized"), ("proxy", "preview")):
                    name, mime = names[variant]
                    with (stage / name).open("rb") as encoded:
                        manifest[section].update(
                            bytes=os.fstat(encoded.fileno()).st_size,
                            sha256=hashlib.file_digest(encoded, "sha256").hexdigest(),
                            mime=mime,
                        )
                (stage / "manifest.json").write_text(store.canonical(manifest))
                footprint = sum(f.stat().st_size for f in stage.iterdir())
                for staged_file in stage.iterdir():
                    with staged_file.open("rb") as file:
                        os.fsync(file.fileno())
                sync_directory(stage)
                with store.transaction(self.database, write=True) as db:
                    authorize(db, scope, write=True)
                    self._check_quota(db, scope, footprint)
                    key = store.register_asset(db, scope.workspace, scope.project, ref)
                    if receipt is not None:
                        receipt.record(db, sha, ref)
                    target = self.root / key
                    if target.exists():
                        raise Problem(500, "MEDIA_KEY_COLLISION")
                    stage.rename(target)
                    published = target
                    sync_directory(self.root)
                return ref
            except BaseException:
                if published is not None:
                    # Never remove committed bytes if the commit outcome is uncertain.
                    with store.transaction(self.database) as db:
                        if not db.execute("SELECT 1 FROM assets WHERE storage_key=?", (published.name,)).fetchone():
                            shutil.rmtree(published)
                raise
            finally:
                if stage.exists():
                    shutil.rmtree(stage)

    def cleanup(self) -> int:
        """Operator recovery under the writer lock; only engine-marked, unregistered dirs."""
        removed = 0
        with self._worker(), store.transaction(self.database, write=True) as db:
            live = {r[0] for r in db.execute("SELECT storage_key FROM assets")}
            for folder in self.root.iterdir():
                if (
                    folder.name in live
                    or not re.fullmatch(r"(stage-)?[0-9a-f]{32}", folder.name)
                    or folder.is_symlink()
                    or not folder.is_dir()
                ):
                    continue
                marker = folder / "owner"
                if marker.is_file() and not marker.is_symlink() and marker.read_text() == OWNED:
                    shutil.rmtree(folder)
                    removed += 1
        return removed

    def _lookup(self, scope, asset_id):
        with store.transaction(self.database) as db:
            authorize(db, scope)
            row = db.execute(
                "SELECT storage_key,metadata FROM assets WHERE workspace_id=? AND project_id=? AND id=?",
                (scope.workspace, scope.project, asset_id),
            ).fetchone()
            if row is None:
                raise Problem(404, "ASSET_NOT_FOUND")
            folder = self.root / row[0]
            if not (folder / "manifest.json").is_file():
                raise Problem(409, "MEDIA_UNAVAILABLE")
            return folder, MediaRef.model_validate_json(row[1]), json.loads((folder / "manifest.json").read_text())

    def metadata(self, scope: Scope, asset_id: str) -> dict:
        return self._lookup(scope, asset_id)[2]

    def resolve(self, scope: Scope, asset_id: str, variant: Variant) -> Resolved:
        folder, ref, manifest = self._lookup(scope, asset_id)
        choices = variants(ref.kind, manifest["original"])
        if variant not in choices:
            raise Problem(422, "INVALID_VARIANT")
        name, mime = choices[variant]
        path = folder / name
        if not path.is_file():
            raise Problem(409, "MEDIA_UNAVAILABLE")
        return Resolved(path, mime, path.stat().st_size)

    def check_ai_inputs(self, scope: Scope, asset_ids: Sequence[str]) -> None:
        """Admission helper only; call on the full selection before scheduling a future job."""
        if not 1 <= len(asset_ids) <= 14:
            raise Problem(413, "JOB_ASSET_COUNT")
        total_bytes = 0
        video_seconds = Fraction()
        for asset_id in asset_ids:
            manifest = self.metadata(scope, asset_id)
            total_bytes += manifest["original_bytes"]
            video = manifest["original"]["video"]
            if video:
                video_seconds += Fraction(video["span"])
        if total_bytes > self.limits.job_bytes or video_seconds > self.limits.job_seconds:
            raise Problem(413, "JOB_INTAKE_LIMIT")

    def stream(self, scope: Scope, asset_id: str, variant: Variant, byte_range: str | None = None) -> "StreamSlice":
        """Resolve after authorization for each GET/HEAD; return a single bounded response."""
        media = self.resolve(scope, asset_id, variant)
        return stream_slice(media, byte_range)


def stream_slice(media: Resolved, byte_range: str | None) -> "StreamSlice":
    """Select one byte range for an already authorized private artifact."""
    first, last = 0, media.size - 1
    if byte_range is not None:
        match = re.fullmatch(r"bytes=([0-9]{0,19})-([0-9]{0,19})", byte_range)
        if not match or not any(match.groups()):
            raise Problem(416, "INVALID_RANGE", size=media.size)
        left, right = match.groups()
        if left:
            first = int(left)
            if right:
                last = min(last, int(right))
        else:
            first = max(0, media.size - int(right))
        if first > last:
            raise Problem(416, "INVALID_RANGE", size=media.size)
    return StreamSlice(media, first, last, byte_range is not None)


@dataclass(frozen=True)
class StreamSlice:
    media: Resolved
    first: int
    last: int
    partial: bool

    @property
    def headers(self):
        headers = {
            "Content-Type": self.media.mime,
            "Accept-Ranges": "bytes",
            "Cache-Control": "private, no-store",
            "Content-Length": str(self.last - self.first + 1),
            "X-Content-Type-Options": "nosniff",
        }
        if self.partial:
            headers["Content-Range"] = f"bytes {self.first}-{self.last}/{self.media.size}"
        return headers

    def chunks(self) -> Iterator[bytes]:
        with self.media.path.open("rb") as f:
            f.seek(self.first)
            remaining = self.last - self.first + 1
            while remaining:
                block = f.read(min(64 * 1024, remaining))
                if not block:
                    raise Problem(409, "MEDIA_UNAVAILABLE")
                remaining -= len(block)
                yield block
