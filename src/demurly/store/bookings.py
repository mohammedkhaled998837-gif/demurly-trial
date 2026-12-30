"""Bookings, their free-day adjustments and the moves booked against them."""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.domain.dates import format_date, parse_date
from demurly.domain.identifiers import normalise_code, require_text
from demurly.specs.enums import BookingStatus
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all, fetch_one, find_one


def create_booking(
    conn: sqlite3.Connection,
    *,
    code: str,
    customer_id: int,
    carrier_id: int,
    bl_number: str,
    vessel: str,
    voyage: str,
    opened_on: str,
) -> int:
    """Open a booking for a customer with a carrier."""
    normalised = normalise_code(code, field="code")
    if find_one(conn, "SELECT id FROM bookings WHERE code = :code", {"code": normalised}):
        raise DemurlyError(ErrorCode.DUPLICATE, f"booking {normalised!r} exists", field="code")
    return execute(
        conn,
        """
        INSERT INTO bookings
            (code, customer_id, carrier_id, bl_number, vessel, voyage, opened_on,
             closed_on, status, created_at)
        VALUES (:code, :customer, :carrier, :bl, :vessel, :voyage, :opened,
                NULL, :status, :at)
        """,
        {
            "code": normalised,
            "customer": customer_id,
            "carrier": carrier_id,
            "bl": require_text(bl_number, field="bl_number", limit=40),
            "vessel": require_text(vessel, field="vessel", limit=80),
            "voyage": require_text(voyage, field="voyage", limit=40),
            "opened": format_date(parse_date(opened_on, field="opened_on")),
            "status": BookingStatus.OPEN.value,
            "at": utc_now(),
        },
    )


def get_booking(conn: sqlite3.Connection, code: str) -> dict[str, Any]:
    """Fetch one booking with its customer and carrier codes."""
    normalised = normalise_code(code, field="code")
    return fetch_one(
        conn,
        """
        SELECT b.*, c.code AS customer_code, k.code AS carrier_code
        FROM bookings b
        JOIN customers c ON c.id = b.customer_id
        JOIN carriers k ON k.id = b.carrier_id
        WHERE b.code = :code
        """,
        {"code": normalised},
        entity="booking",
        key=code,
    )


def get_booking_by_id(conn: sqlite3.Connection, booking_id: int) -> dict[str, Any]:
    """Fetch one booking by primary key."""
    return fetch_one(
        conn,
        "SELECT * FROM bookings WHERE id = :id",
        {"id": booking_id},
        entity="booking",
        key=booking_id,
    )


def list_bookings(
    conn: sqlite3.Connection,
    *,
    status: BookingStatus | None = None,
    customer_code: str | None = None,
) -> list[dict[str, Any]]:
    """Bookings newest first, filtered by status and customer."""
    return fetch_all(
        conn,
        """
        SELECT b.*, c.code AS customer_code, k.code AS carrier_code
        FROM bookings b
        JOIN customers c ON c.id = b.customer_id
        JOIN carriers k ON k.id = b.carrier_id
        WHERE (:status IS NULL OR b.status = :status)
          AND (:customer IS NULL OR c.code = :customer)
        ORDER BY b.opened_on DESC, b.code
        """,
        {
            "status": None if status is None else status.value,
            "customer": (
                None if customer_code is None else normalise_code(customer_code, field="customer")
            ),
        },
    )


def set_booking_status(
    conn: sqlite3.Connection, booking_id: int, status: BookingStatus, *, closed_on: str | None
) -> None:
    """Write a booking status and its closing date."""
    execute(
        conn,
        "UPDATE bookings SET status = :status, closed_on = :closed WHERE id = :id",
        {"status": status.value, "closed": closed_on, "id": booking_id},
    )


def add_booking_free_days(
    conn: sqlite3.Connection,
    *,
    booking_id: int,
    charge_kind: str,
    days: int,
    reason: str,
    created_by: str,
) -> int:
    """Record a negotiated adjustment to a booking's free time."""
    return execute(
        conn,
        """
        INSERT INTO booking_free_days
            (booking_id, charge_kind, days, reason, created_by, created_at)
        VALUES (:booking, :kind, :days, :reason, :by, :at)
        """,
        {
            "booking": booking_id,
            "kind": charge_kind,
            "days": days,
            "reason": reason,
            "by": created_by,
            "at": utc_now(),
        },
    )


def free_days_adjustment(conn: sqlite3.Connection, *, booking_id: int, charge_kind: str) -> int:
    """The sum of negotiated free-day adjustments on a booking."""
    row = conn.execute(
        """
        SELECT COALESCE(SUM(days), 0) AS total FROM booking_free_days
        WHERE booking_id = :booking AND charge_kind = :kind
        """,
        {"booking": booking_id, "kind": charge_kind},
    ).fetchone()
    return int(row["total"]) if row is not None else 0


def list_free_days(conn: sqlite3.Connection, booking_id: int) -> list[dict[str, Any]]:
    """Every free-day adjustment on a booking, newest first."""
    return fetch_all(
        conn,
        """
        SELECT charge_kind, days, reason, created_by, created_at
        FROM booking_free_days
        WHERE booking_id = :booking
        ORDER BY id DESC
        """,
        {"booking": booking_id},
    )
