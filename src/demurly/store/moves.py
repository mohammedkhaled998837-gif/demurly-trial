"""Equipment moves: the physical events a charge clock is measured between."""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.domain.dates import event_date, format_date
from demurly.specs.enums import MoveKind
from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all, fetch_one, find_one


def insert_move(
    conn: sqlite3.Connection,
    *,
    container_id: int,
    booking_id: int,
    kind: MoveKind,
    location_id: int,
    occurred_on: str,
    note: str = "",
) -> int:
    """Insert one equipment move."""
    return execute(
        conn,
        """
        INSERT INTO moves
            (container_id, booking_id, kind, location_id, occurred_on, note, created_at)
        VALUES (:container, :booking, :kind, :location, :occurred, :note, :at)
        """,
        {
            "container": container_id,
            "booking": booking_id,
            "kind": kind.value,
            "location": location_id,
            "occurred": format_date(event_date(occurred_on, field="occurred_on")),
            "note": note,
            "at": utc_now(),
        },
    )


def list_changes(conn: sqlite3.Connection, move_id: int) -> list[dict[str, Any]]:
    """Every dated change made to one move, in the order the desk made them."""
    return [
        dict(row)
        for row in conn.execute(
            "SELECT * FROM move_changes WHERE move_id=? ORDER BY id", (move_id,)
        )
    ]


def list_moves(
    conn: sqlite3.Connection,
    *,
    container_id: int | None = None,
    booking_id: int | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Moves in time order, with the location code attached."""
    return fetch_all(
        conn,
        """
        SELECT m.*, l.code AS location_code, c.number AS container_number
        FROM moves m
        JOIN locations l ON l.id = m.location_id
        JOIN containers c ON c.id = m.container_id
        JOIN container_types t ON t.id = c.type_id
        WHERE (:container IS NULL OR m.container_id = :container)
          AND (:booking IS NULL OR m.booking_id = :booking)
        ORDER BY m.occurred_on, m.id
        LIMIT :limit
        """,
        {"container": container_id, "booking": booking_id, "limit": limit},
    )


def first_move_after(
    conn: sqlite3.Connection,
    *,
    container_id: int,
    booking_id: int,
    kind: MoveKind,
    after: str | None = None,
) -> dict[str, Any] | None:
    """The earliest move of a kind, optionally strictly after a date."""
    if after is None:
        return find_one(
            conn,
            """
            SELECT * FROM moves
            WHERE container_id = :container AND booking_id = :booking AND kind = :kind
            ORDER BY occurred_on, id
            LIMIT 1
            """,
            {"container": container_id, "booking": booking_id, "kind": kind.value},
        )
    return find_one(
        conn,
        """
        SELECT * FROM moves
        WHERE container_id = :container AND booking_id = :booking AND kind = :kind
          AND occurred_on > :after
        ORDER BY occurred_on, id
        LIMIT 1
        """,
        {"container": container_id, "booking": booking_id, "kind": kind.value, "after": after},
    )


def get_move_by_id(conn: sqlite3.Connection, move_id: int) -> dict[str, Any]:
    """Fetch one move with its location code."""
    return fetch_one(
        conn,
        """
        SELECT m.*, l.code AS location_code, c.number AS container_number
        FROM moves m
        JOIN locations l ON l.id = m.location_id
        JOIN containers c ON c.id = m.container_id
        JOIN container_types t ON t.id = c.type_id
        WHERE m.id = :id
        """,
        {"id": move_id},
        entity="move",
        key=move_id,
    )


def last_move(
    conn: sqlite3.Connection, *, container_id: int, booking_id: int | None = None
) -> dict[str, Any] | None:
    """The newest move recorded for a container, on any booking or on one."""
    return find_one(
        conn,
        """
        SELECT * FROM moves
        WHERE container_id = :container AND (:booking IS NULL OR booking_id = :booking)
        ORDER BY occurred_on DESC, id DESC
        LIMIT 1
        """,
        {"container": container_id, "booking": booking_id},
    )


def open_clocks(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every charge clock that has started and not been closed.

    A clock is opened by a discharge (demurrage) or a gate-out (detention) and
    closed by the move that ends it. What is open is the equipment still standing
    somewhere costing somebody money, and it is the only list a desk can act on
    before the bill exists.
    """
    return fetch_all(
        conn,
        """
        SELECT c.id AS container_id,
               c.number AS container_number,
               t.code AS type_code,
               b.id AS booking_id,
               b.code AS booking_code,
               cu.code AS customer_code,
               m.kind AS opening_kind,
               MIN(m.occurred_on) AS opened_on,
               m.location_id AS location_id
        FROM moves m
        JOIN containers c ON c.id = m.container_id
        JOIN container_types t ON t.id = c.type_id
        JOIN bookings b ON b.id = m.booking_id
        JOIN customers cu ON cu.id = b.customer_id
        WHERE m.kind IN ('discharge', 'gate_out')
          AND NOT EXISTS (
              SELECT 1 FROM moves n
              WHERE n.container_id = m.container_id
                AND n.booking_id = m.booking_id
                AND n.kind = CASE m.kind WHEN 'discharge' THEN 'gate_out' ELSE 'empty_return' END
                AND n.occurred_on >= m.occurred_on
          )
        GROUP BY c.id, b.id, m.kind
        ORDER BY opened_on, c.number
        """,
        {},
    )
