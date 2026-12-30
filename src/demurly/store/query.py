"""Small query helpers shared by the repositories.

The helpers exist so that "row is missing" is always a typed refusal with the
entity and key in the message, instead of a ``TypeError`` three layers up.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from typing import Any

from demurly.specs.errors import DemurlyError, ErrorCode

Params = Mapping[str, Any] | Sequence[Any]


def fetch_one(
    conn: sqlite3.Connection,
    sql: str,
    params: Params,
    *,
    entity: str,
    key: object,
) -> dict[str, Any]:
    """Return exactly one row as a dict, or refuse with ``NOT_FOUND``."""
    row = conn.execute(sql, params).fetchone()
    if row is None:
        raise DemurlyError(ErrorCode.NOT_FOUND, f"{entity} {key!r} does not exist", field=entity)
    return dict(row)


def find_one(conn: sqlite3.Connection, sql: str, params: Params = ()) -> dict[str, Any] | None:
    """Return one row as a dict, or ``None`` when nothing matches."""
    row = conn.execute(sql, params).fetchone()
    return None if row is None else dict(row)


def fetch_all(conn: sqlite3.Connection, sql: str, params: Params = ()) -> list[dict[str, Any]]:
    """Return every matching row as a list of dicts."""
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def execute(conn: sqlite3.Connection, sql: str, params: Params = ()) -> int:
    """Run a write statement and return its last row id."""
    cursor = conn.execute(sql, params)
    return int(cursor.lastrowid or 0)


def exists(conn: sqlite3.Connection, sql: str, params: Params = ()) -> bool:
    """True when the query returns at least one row."""
    return conn.execute(sql, params).fetchone() is not None


def duplicate_error(entity: str, key: str, value: str) -> DemurlyError:
    """The refusal a unique column raises, worded the same everywhere."""
    return DemurlyError(ErrorCode.DUPLICATE, f"{entity} {value!r} already exists", field=key)
