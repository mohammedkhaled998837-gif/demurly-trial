"""The audit trail: every mutation leaves one row, with a named actor.

The trail is attribution, not authentication - the CLI trusts the operator name
it is given. What it guarantees is that no mutation can happen without one, and
that the row carries the before/after facts a reviewer needs.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from typing import Any

from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all


def require_actor(actor: str) -> str:
    """Trim and validate the actor name, refusing an empty one."""
    cleaned = actor.strip()
    if not cleaned:
        raise DemurlyError(
            ErrorCode.ACTOR_REQUIRED,
            "every mutation needs a named actor; pass --actor",
            field="actor",
        )
    if len(cleaned) > 120:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            "the actor name is longer than 120 characters",
            field="actor",
        )
    return cleaned


def record(
    conn: sqlite3.Connection,
    *,
    actor: str,
    action: str,
    entity: str,
    entity_id: int,
    detail: Mapping[str, Any] | None = None,
) -> int:
    """Append one audit row; returns its id."""
    cleaned = require_actor(actor)
    if not action.strip() or not entity.strip():
        raise ValueError("audit rows need an action and an entity")
    payload = json.dumps(dict(detail or {}), sort_keys=True, default=str)
    return execute(
        conn,
        """
        INSERT INTO audit_log (ts, actor, action, entity, entity_id, detail_json)
        VALUES (:ts, :actor, :action, :entity, :entity_id, :detail)
        """,
        {
            "ts": utc_now(),
            "actor": cleaned,
            "action": action,
            "entity": entity,
            "entity_id": entity_id,
            "detail": payload,
        },
    )


def entries_for(
    conn: sqlite3.Connection, *, entity: str, entity_id: int, limit: int = 50
) -> list[dict[str, Any]]:
    """Audit rows for one record, newest first."""
    rows = fetch_all(
        conn,
        """
        SELECT id, ts, actor, action, entity, entity_id, detail_json
        FROM audit_log
        WHERE entity = :entity AND entity_id = :entity_id
        ORDER BY id DESC
        LIMIT :limit
        """,
        {"entity": entity, "entity_id": entity_id, "limit": limit},
    )
    for row in rows:
        row["detail"] = json.loads(row.pop("detail_json"))
    return rows


def recent(conn: sqlite3.Connection, *, limit: int = 50) -> list[dict[str, Any]]:
    """The newest audit rows across every entity."""
    rows = fetch_all(
        conn,
        """
        SELECT id, ts, actor, action, entity, entity_id, detail_json
        FROM audit_log
        ORDER BY id DESC
        LIMIT :limit
        """,
        {"limit": limit},
    )
    for row in rows:
        row["detail"] = json.loads(row.pop("detail_json"))
    return rows


def actor_of(conn: sqlite3.Connection, *, action: str, entity: str, entity_id: int) -> str | None:
    """Who recorded a given action against an entity, if anyone did."""
    rows = fetch_all(
        conn,
        """
        SELECT actor FROM audit_log
        WHERE action = :action AND entity = :entity AND entity_id = :entity_id
        ORDER BY id LIMIT 1
        """,
        {"action": action, "entity": entity, "entity_id": entity_id},
    )
    return None if not rows else str(rows[0]["actor"])
