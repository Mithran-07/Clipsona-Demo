"""SQLite transactions and the trusted media-owner integration boundary."""

import json
import secrets
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from .timeline import MediaRef


def digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def stamp() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def connect(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


@contextmanager
def transaction(path: Path, *, write: bool = False) -> Iterator[sqlite3.Connection]:
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
        db.commit()
    finally:
        db.close()  # SQLite rolls back any open transaction.


def apply_migration(db: sqlite3.Connection, number: int) -> None:
    sql = Path(__file__).with_name(f"migration_{number:03}.sql").read_text()
    statement = ""
    for line in sql.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            db.execute(statement)
            statement = ""
    if statement.strip():
        raise ValueError("incomplete migration")
    db.execute("INSERT INTO migrations VALUES(?)", (number,))


def initialize(path: Path) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = connect(path)
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS migrations(version INTEGER PRIMARY KEY)")
        versions = [r[0] for r in db.execute("SELECT version FROM migrations ORDER BY version")]
        if versions not in ([], [1], [1, 2], [1, 2, 3]):
            raise RuntimeError("unsupported database migration version")
        if not versions:
            apply_migration(db, 1)
            db.execute("INSERT INTO users VALUES('local','Local operator')")
            db.execute("INSERT INTO workspaces VALUES('w_demo','Local workspace')")
            db.execute("INSERT INTO memberships VALUES('w_demo','local','owner')")
        if 2 not in versions:
            apply_migration(db, 2)
        if 3 not in versions:
            apply_migration(db, 3)
        db.commit()
    finally:
        db.close()


def pairing_code(path: Path) -> str:
    code = secrets.token_urlsafe(24)
    with transaction(path, write=True) as db:
        db.execute("DELETE FROM pairing")
        db.execute("INSERT INTO pairing VALUES(?,?,?)", (digest(code), "local", int(time.time()) + 300))
    return code


def register_asset(db: sqlite3.Connection, workspace: str, project: str, metadata: MediaRef) -> str:
    """Trusted CP1-B caller supplies verified decoded metadata and a server-assigned asset ID.
    Returns an opaque relative directory key for private original/conform/proxy variants.
    Must be called under an authorized project transaction, after successful media preparation.
    """
    key = uuid4().hex
    db.execute(
        "INSERT INTO assets VALUES(?,?,?,?,?)", (metadata.id, workspace, project, metadata.model_dump_json(), key)
    )
    return key
