"""Credit holds: a controller stopping an account by hand, and lifting it again."""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all, fetch_one


def insert_hold(
    conn: sqlite3.Connection,
    *,
    customer_id: int,
    reason: str,
    placed_on: str,
    placed_by: str,
    exposure_cents: int = 0,
) -> int:
    """Stop an account, with the day, the reason and what it owed at the time."""
    return execute(
        conn,
        """
        INSERT INTO credit_holds
            (customer_id, reason, placed_on, placed_by, exposure_cents, created_at)
        VALUES
            (:customer_id, :reason, :placed_on, :placed_by, :exposure_cents, :created_at)
        """,
        {
            "customer_id": customer_id,
            "reason": reason,
            "placed_on": placed_on,
            "placed_by": placed_by,
            "exposure_cents": exposure_cents,
            "created_at": utc_now(),
        },
    )


def get_hold(conn: sqlite3.Connection, hold_id: int) -> dict[str, Any]:
    """One hold with the customer it is about."""
    return fetch_one(
        conn,
        """
        SELECT h.*, cu.code AS customer_code, cu.name AS customer_name
        FROM credit_holds h
        JOIN customers cu ON cu.id = h.customer_id
        WHERE h.id = :id
        """,
        {"id": hold_id},
        entity="credit hold",
        key=hold_id,
    )


def open_hold(
    conn: sqlite3.Connection, customer_id: int, *, as_of: str | None = None
) -> dict[str, Any] | None:
    """The standing hold on a customer, if there is one."""
    rows = fetch_all(
        conn,
        """
        SELECT h.* FROM credit_holds h
        WHERE h.customer_id = :customer_id
        AND (:day IS NULL OR h.placed_on<=:day)
        AND (h.released_on IS NULL OR h.released_on>:day)
        ORDER BY h.placed_on DESC, h.id DESC
        """,
        {"customer_id": customer_id, "day": as_of},
    )
    return rows[0] if rows else None


def list_holds(
    conn: sqlite3.Connection,
    *,
    open_only: bool = True,
    customer_code: str | None = None,
) -> list[dict[str, Any]]:
    """Holds newest first, open ones by default."""
    return fetch_all(
        conn,
        """
        SELECT h.*, cu.code AS customer_code, cu.name AS customer_name
        FROM credit_holds h
        JOIN customers cu ON cu.id = h.customer_id
        WHERE (:open_only = 0 OR h.released_on IS NULL)
          AND (:customer IS NULL OR cu.code = :customer)
        ORDER BY h.placed_on DESC, h.id DESC
        """,
        {"open_only": 1 if open_only else 0, "customer": customer_code},
    )


def open_hold_codes(conn: sqlite3.Connection) -> dict[str, str]:
    """Every customer currently stopped, mapped to the reason given."""
    rows = fetch_all(
        conn,
        """
        SELECT cu.code AS customer_code, h.reason AS reason
        FROM credit_holds h
        JOIN customers cu ON cu.id = h.customer_id
        WHERE h.released_on IS NULL
        ORDER BY h.placed_on, h.id
        """,
    )
    return {str(row["customer_code"]): str(row["reason"]) for row in rows}


def open_hold_details(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Every customer currently stopped, with the reason and the day it started."""
    rows = fetch_all(
        conn,
        """
        SELECT cu.code AS customer_code, h.reason AS reason, h.placed_on AS placed_on
        FROM credit_holds h
        JOIN customers cu ON cu.id = h.customer_id
        WHERE h.released_on IS NULL
        ORDER BY h.placed_on, h.id
        """,
    )
    return {
        str(row["customer_code"]): {
            "reason": str(row["reason"]),
            "placed_on": str(row["placed_on"]),
        }
        for row in rows
    }


def release_hold(
    conn: sqlite3.Connection,
    *,
    hold_id: int,
    released_on: str,
    released_by: str,
    release_reason: str,
) -> None:
    """Lift a hold, keeping who lifted it and why."""
    execute(
        conn,
        """
        UPDATE credit_holds
        SET released_on = :released_on, released_by = :released_by,
            release_reason = :release_reason
        WHERE id = :id AND released_on IS NULL
        """,
        {
            "released_on": released_on,
            "released_by": released_by,
            "release_reason": release_reason,
            "id": hold_id,
        },
    )


__all__ = [
    "get_hold",
    "insert_hold",
    "list_holds",
    "open_hold",
    "open_hold_codes",
    "open_hold_details",
    "release_hold",
]
