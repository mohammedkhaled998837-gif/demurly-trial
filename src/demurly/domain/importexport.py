"""Verified backups: a zip with the ledger and a checksummed manifest.

A restore verifies the manifest, the schema version, SQLite's own integrity check
and the foreign keys before it hands the file over, because a backup that
restores into a broken ledger is worse than no backup at all.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.specs.schema import SCHEMA_VERSION
from demurly.store.db import Database
from demurly.store.tables import COUNT_SQL

MOVE_COLUMNS = ("container", "booking", "kind", "location", "occurred_on", "note")
HOLIDAY_COLUMNS = ("day", "name")
MANIFEST_NAME = "manifest.json"
LEDGER_NAME = "ledger.db"


def table_counts(conn: sqlite3.Connection) -> dict[str, int]:
    """Row counts for every table the manifest records."""
    counts: dict[str, int] = {}
    for table, count_sql in COUNT_SQL.items():
        row = conn.execute(count_sql).fetchone()
        counts[table] = int(row["total"]) if row is not None else 0
    return counts


def export_backup(db: Database, *, path: Path) -> dict[str, Any]:
    """Write a verified zip backup: the ledger plus a manifest."""
    path = Path(path).expanduser().resolve()
    if path.exists():
        raise DemurlyError(
            ErrorCode.DATABASE_EXISTS, f"{path} already exists; choose a new name", field="path"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    counts = table_counts(db.connection)
    schema_version = db.schema_version
    with tempfile.TemporaryDirectory() as workspace:
        snapshot = Path(workspace) / LEDGER_NAME
        target = sqlite3.connect(str(snapshot))
        try:
            db.connection.backup(target)
        finally:
            target.close()
        os.chmod(snapshot, 0o600)
        digest = hashlib.sha256(snapshot.read_bytes()).hexdigest()
        manifest = {
            "format": "demurly-backup",
            "version": 1,
            "schema_version": schema_version,
            "sha256": digest,
            "counts": counts,
        }
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(snapshot, LEDGER_NAME)
            archive.writestr(MANIFEST_NAME, json.dumps(manifest, indent=2, sort_keys=True))
    os.chmod(path, 0o600)
    return {"path": str(path), "sha256": digest, "counts": counts, "schema_version": schema_version}


def restore_backup(*, backup_path: Path, target_path: Path) -> dict[str, Any]:
    """Verify a backup and restore it to a new path."""
    backup_path = Path(backup_path).expanduser().resolve()
    target_path = Path(target_path).expanduser().resolve()
    if not backup_path.exists():
        raise DemurlyError(ErrorCode.NOT_FOUND, f"{backup_path} does not exist", field="path")
    if target_path.exists():
        raise DemurlyError(
            ErrorCode.DATABASE_EXISTS,
            f"{target_path} already exists; restore into a new path",
            field="path",
        )
    with zipfile.ZipFile(backup_path) as archive:
        names = set(archive.namelist())
        if MANIFEST_NAME not in names or LEDGER_NAME not in names:
            raise DemurlyError(
                ErrorCode.BACKUP_INTEGRITY,
                "the backup is missing its manifest or ledger",
                field="path",
            )
        manifest = json.loads(archive.read(MANIFEST_NAME))
        if manifest.get("format") != "demurly-backup":
            raise DemurlyError(
                ErrorCode.BACKUP_INTEGRITY, "the backup format marker is unknown", field="path"
            )
        if int(manifest.get("schema_version", 0)) > SCHEMA_VERSION:
            raise DemurlyError(
                ErrorCode.BACKUP_INTEGRITY,
                f"the backup schema {manifest.get('schema_version')} is newer than this build",
                field="path",
            )
        with tempfile.TemporaryDirectory() as workspace:
            extracted = Path(workspace) / LEDGER_NAME
            with archive.open(LEDGER_NAME) as source, extracted.open("wb") as destination:
                shutil.copyfileobj(source, destination)
            digest = hashlib.sha256(extracted.read_bytes()).hexdigest()
            if digest != manifest.get("sha256"):
                raise DemurlyError(
                    ErrorCode.BACKUP_INTEGRITY,
                    "the ledger does not match the manifest checksum",
                    field="path",
                )
            _verify_ledger(extracted, manifest)
            target_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(extracted, target_path)
    os.chmod(target_path, 0o600)
    return {
        "path": str(target_path),
        "schema_version": manifest["schema_version"],
        "counts": manifest["counts"],
    }


def _verify_ledger(path: Path, manifest: dict[str, Any]) -> None:
    connection = sqlite3.connect(str(path))
    connection.row_factory = sqlite3.Row
    try:
        check = connection.execute("PRAGMA integrity_check").fetchone()
        if check is None or str(check[0]) != "ok":
            raise DemurlyError(
                ErrorCode.BACKUP_INTEGRITY, "SQLite reports structural damage", field="path"
            )
        violations = connection.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise DemurlyError(
                ErrorCode.BACKUP_INTEGRITY,
                f"{len(violations)} foreign key violation(s) in the backup",
                field="path",
            )
        counts = table_counts(connection)
        if counts != manifest.get("counts"):
            raise DemurlyError(
                ErrorCode.BACKUP_INTEGRITY,
                "the backup row counts do not match the manifest",
                field="path",
            )
    finally:
        connection.close()
