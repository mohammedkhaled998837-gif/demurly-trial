"""One SQLite ledger: connection policy, transaction boundaries, migrations.

Every multi-row write runs inside a single ``BEGIN IMMEDIATE`` transaction, and
rules that read before they write re-read inside that same lock. Nested calls
join the outer transaction through savepoints so a service function can be
composed without opening a second write window.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.specs.schema import MIGRATIONS, SCHEMA_VERSION

FILE_MODE = 0o600


def now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now() -> str:
    """Timestamp written into audit rows, in UTC with an explicit offset."""
    return now().isoformat(timespec="seconds")


# Savepoint names are the only identifiers this module puts into SQL text, so they come
# from a fixed tuple rather than from anything computed, and a nesting deeper than the
# tuple is refused instead of being spelled out into the statement.
SAVEPOINT_NAMES: tuple[str, ...] = tuple(f"nested_{depth}" for depth in range(1, 33))


def savepoint_name(depth: int) -> str:
    """The literal savepoint name for a nesting depth, refusing one past the list."""
    if not 1 <= depth <= len(SAVEPOINT_NAMES):
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"a transaction cannot nest {depth} deep; the limit is {len(SAVEPOINT_NAMES)}",
            field="depth",
        )
    return SAVEPOINT_NAMES[depth - 1]


class Database:
    """A connection wrapper that owns its transaction depth and pragmas."""

    def __init__(self, connection: sqlite3.Connection, path: Path) -> None:
        self._conn = connection
        self.path = path
        self._depth = 0
        self.upgrades: list[int] = []

    # ------------------------------------------------------------------ open
    @classmethod
    def create(cls, path: Path) -> Database:
        """Create a new ledger, refusing to overwrite an existing file."""
        if path.exists():
            raise DemurlyError(
                ErrorCode.DATABASE_EXISTS,
                f"{path} already exists; choose a new path or open it instead",
                field="db",
            )
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, FILE_MODE)
        os.close(descriptor)
        os.chmod(path, FILE_MODE)
        database = cls._connect(path)
        database.apply_migrations()
        return database

    @classmethod
    def open(cls, path: Path) -> Database:
        """Open an existing ledger and bring it up to the current schema."""
        if not path.exists():
            raise DemurlyError(
                ErrorCode.DATABASE_MISSING,
                f"{path} does not exist; run 'demurly init --db {path}' first",
                field="db",
            )
        database = cls._connect(path)
        try:
            database.upgrades = database.apply_migrations()
        except BaseException:
            database.close()
            raise
        return database

    @classmethod
    def _connect(cls, path: Path) -> Database:
        try:
            connection = sqlite3.connect(str(path), isolation_level=None)
        except sqlite3.DatabaseError as exc:
            raise DemurlyError(
                ErrorCode.DATABASE_MISSING,
                f"{path} cannot be opened as a SQLite database: {exc}",
                field="db",
            ) from exc
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA journal_mode = DELETE")
            connection.execute("PRAGMA synchronous = FULL")
            connection.execute("PRAGMA busy_timeout = 5000")
        except sqlite3.DatabaseError as exc:
            connection.close()
            raise DemurlyError(
                ErrorCode.DATABASE_MISSING,
                f"{path} is not a usable SQLite database: {exc}",
                field="db",
            ) from exc
        return cls(connection, path)

    # ------------------------------------------------------------ migration
    def apply_migrations(self) -> list[int]:
        """Apply every migration the ledger is missing, one transaction each."""
        applied = self._applied_migrations()
        versions = [version for version, _ in applied]
        if versions and versions != list(range(1, len(versions) + 1)):
            raise DemurlyError(
                ErrorCode.MIGRATION_CONFLICT,
                f"applied migrations are not contiguous: {versions}",
                field="db",
            )
        known = {migration.version: migration.name for migration in MIGRATIONS}
        for version, name in applied:
            if known.get(version) != name:
                raise DemurlyError(
                    ErrorCode.MIGRATION_CONFLICT,
                    f"migration {version} is recorded as {name!r} but the catalogue says "
                    f"{known.get(version)!r}",
                    field="db",
                )
        if versions and versions[-1] > SCHEMA_VERSION:
            raise DemurlyError(
                ErrorCode.MIGRATION_CONFLICT,
                f"ledger schema {versions[-1]} is newer than this build ({SCHEMA_VERSION})",
                field="db",
            )
        pending = [migration for migration in MIGRATIONS if migration.version not in versions]
        for migration in pending:
            try:
                with self.transaction():
                    for statement in migration.statements:
                        self._conn.execute(statement)
                    if migration.version == 28:
                        from demurly.store.legacy import recover_terms

                        recover_terms(self._conn)
                    self._conn.execute(
                        "INSERT INTO schema_migrations "
                        "(version, name, applied_at) VALUES (?, ?, ?)",
                        (migration.version, migration.name, utc_now()),
                    )
            except sqlite3.Error as exc:
                raise DemurlyError(
                    ErrorCode.MIGRATION_CONFLICT,
                    f"migration {migration.version} ({migration.name}) failed: {exc}",
                    field="db",
                ) from exc
        return [migration.version for migration in pending]

    def _applied_migrations(self) -> list[tuple[int, str]]:
        exists = self._conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'"
        ).fetchone()
        if exists is None:
            return []
        rows = self._conn.execute(
            "SELECT version, name FROM schema_migrations ORDER BY version"
        ).fetchall()
        return [(int(row["version"]), str(row["name"])) for row in rows]

    @property
    def schema_version(self) -> int:
        """Version recorded in the ledger, or 0 for an empty file."""
        applied = self._applied_migrations()
        return applied[-1][0] if applied else 0

    # ---------------------------------------------------------- transactions
    @contextmanager
    def transaction(self, *, immediate: bool = True) -> Iterator[sqlite3.Connection]:
        """Run a block atomically; nested blocks become savepoints."""
        if self._depth == 0:
            self._conn.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
            self._depth = 1
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                self._depth = 0
                raise
            self._conn.execute("COMMIT")
            self._depth = 0
            return
        name = savepoint_name(self._depth)
        self._conn.execute(f"SAVEPOINT {name}")
        self._depth += 1
        try:
            yield self._conn
        except BaseException:
            self._conn.execute(f"ROLLBACK TO {name}")
            self._conn.execute(f"RELEASE {name}")
            self._depth -= 1
            raise
        self._conn.execute(f"RELEASE {name}")
        self._depth -= 1

    @property
    def connection(self) -> sqlite3.Connection:
        """Raw connection, for repositories that only read."""
        return self._conn

    # ------------------------------------------------------------- integrity
    def foreign_key_violations(self) -> list[str]:
        """Rows that break a foreign key, for the doctor command and restore."""
        rows = self._conn.execute("PRAGMA foreign_key_check").fetchall()
        return [f"{row[0]}:{row[1]}" for row in rows]

    def integrity_problems(self) -> list[str]:
        """Structural problems reported by SQLite itself."""
        row = self._conn.execute("PRAGMA integrity_check").fetchone()
        if row is None:
            return ["integrity_check returned no result"]
        result = str(row[0])
        return [] if result == "ok" else [result]

    def close(self) -> None:
        """Close the connection, ignoring a double close."""
        try:
            self._conn.close()
        except sqlite3.ProgrammingError:
            return
