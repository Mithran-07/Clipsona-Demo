"""Project and revision operations. Call inside the authorized request transaction."""

import json
import sqlite3
from uuid import uuid4

from .store import canonical, stamp
from .timeline import MediaRef, TimelineV1, empty_timeline, manual_provenance


class Problem(Exception):
    def __init__(self, status: int, code: str, **fields):
        self.status, self.code, self.fields = status, code, fields
        super().__init__(code)


def project_row(db, w, p):
    row = db.execute("SELECT * FROM projects WHERE workspace_id=? AND id=?", (w, p)).fetchone()
    if row is None:
        raise Problem(404, "NOT_FOUND")
    return row


def version(db, w, p, number) -> TimelineV1:
    row = db.execute(
        "SELECT document FROM revisions WHERE workspace_id=? AND project_id=? AND revision=?", (w, p, number)
    ).fetchone()
    if row is None:
        raise Problem(404, "NOT_FOUND")
    return TimelineV1.model_validate_json(row[0])


def append(db, doc, actor, source):
    db.execute(
        "INSERT INTO revisions VALUES(?,?,?,?,?,?)",
        (doc.workspace_id, doc.project_id, doc.revision, source, actor, doc.model_dump_json()),
    )
    db.execute(
        "UPDATE projects SET head=? WHERE workspace_id=? AND id=?", (doc.revision, doc.workspace_id, doc.project_id)
    )


def create(db, w, name, actor):
    project_id = uuid4().hex
    doc = empty_timeline(w, project_id, stamp())
    db.execute("INSERT INTO projects VALUES(?,?,?,1)", (w, project_id, name))
    append(db, doc, actor, "create")
    return summary(project_row(db, w, project_id), doc)


def summary(row, doc):
    return dict(
        id=row["id"],
        name=row["name"],
        workspace_id=row["workspace_id"],
        mode="manual",
        head_revision=row["head"],
        updated_at=doc.updated_at,
    )


def asset(db, w, p, asset_id) -> MediaRef:
    row = db.execute(
        "SELECT metadata FROM assets WHERE workspace_id=? AND project_id=? AND id=?", (w, p, asset_id)
    ).fetchone()
    if not row:
        raise Problem(404, "ASSET_NOT_FOUND")
    return MediaRef.model_validate_json(row[0])


def verify_assets(db, doc):
    for submitted in doc.assets:
        if submitted != asset(db, doc.workspace_id, doc.project_id, submitted.id):
            raise Problem(422, "ASSET_METADATA_MISMATCH", asset_id=submitted.id)


def derive_provenance(doc, previous):
    by_id = {s.id: s for s in previous.sequence}
    for segment in doc.sequence:
        old = by_id.get(segment.id)
        expected = old.provenance if old else manual_provenance(segment.id)
        if segment.provenance != expected:
            raise Problem(422, "PROVENANCE_MISMATCH", segment_id=segment.id)
        if old:
            changed = set(expected.modified_fields)
            for field in ("asset_id", "src_in", "src_out", "audio"):
                if getattr(segment, field) != getattr(old, field):
                    changed.add(field)
            segment.provenance = expected.model_copy(update={"modified_fields": sorted(changed)})
    old_cues = {c.id: c for c in previous.captions}
    for c in doc.captions:
        expected = old_cues[c.id].origin if c.id in old_cues else "manual"
        if c.origin != expected:
            raise Problem(422, "CAPTION_ORIGIN_MISMATCH", caption_id=c.id)


def prepare(db, previous, submitted, *, generated=False, lineage=None):
    doc = TimelineV1.model_validate(submitted.model_dump())
    for key in ("project_id", "workspace_id", "revision", "created_at", "updated_at", "brand_profile_version_id"):
        if getattr(doc, key) != getattr(previous, key):
            raise Problem(422, "SERVER_FIELD_MISMATCH", field=key)
    derive_provenance(doc, previous)
    verify_assets(db, doc)
    if generated:
        if previous.revision != 1 or previous.sequence or previous.captions or previous.music or not doc.sequence:
            raise Problem(409, "PRISTINE_PROJECT_REQUIRED")
        for segment in doc.sequence:
            segment.provenance = segment.provenance.model_copy(
                update={
                    "origin": "deterministic",
                    "evidence_ids": [segment.asset_id],
                    "reason": "Synthetic first cut from registered source",
                    **(lineage or {}).get(segment.id, {}),
                }
            )
        for cue in doc.captions:
            cue.origin = "deterministic"
    return TimelineV1.model_validate(doc.model_dump())


def save(db: sqlite3.Connection, w, p, actor, head, submitted, restore_from=None, *, generated=False, lineage=None):
    previous = version(db, w, p, head)
    if restore_from is not None:
        doc = version(db, w, p, restore_from)
        verify_assets(db, doc)
        source = f"restore:{restore_from}"
    else:
        doc = prepare(db, previous, submitted, generated=generated, lineage=lineage)
        if doc == previous:
            return previous
        source = "generated" if generated else "edit"
    doc = doc.model_copy(update={"revision": head + 1, "updated_at": stamp()})
    append(db, doc, actor, source)
    return doc


def receipt(db, identity, fingerprint, fn):
    old = db.execute(
        "SELECT digest,result FROM requests WHERE workspace_id=? AND actor=? AND operation=? AND key=?", identity
    ).fetchone()
    if old:
        if fingerprint != old[0]:
            raise Problem(409, "KEY_REUSED")
        result = json.loads(old[1])
    else:
        result = fn()  # [wire response, status, revision] in the same transaction
        db.execute("INSERT INTO requests VALUES(?,?,?,?,?,?)", (*identity, fingerprint, canonical(result)))
    return result
