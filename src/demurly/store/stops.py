"""Clock stops: days the equipment was not the customer's to return.

A terminal closure, a customs hold or a strike is not the shipper's fault, and a
carrier that bills through it credits it back. A stop is recorded against a
container and a charge kind, and the clock subtracts the days it covers.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.domain.dates import format_date, parse_date
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all


def insert_stop(
    conn: sqlite3.Connection,
    *,
    container_id: int,
    booking_id: int,
    charge_kind: ChargeKind,
    start_on: str,
    end_on: str,
    reason: str,
    created_by: str,
) -> int:
    """Record a stopped window against one clock."""
    start = parse_date(start_on, field="start_on")
    end = parse_date(end_on, field="end_on")
    if end < start:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"a stop cannot end before it starts: {start_on}..{end_on}",
            field="end_on",
        )
    return execute(
        conn,
        """
        INSERT INTO clock_stops
            (container_id, booking_id, charge_kind, start_on, end_on, reason,
             created_by, created_at)
        VALUES (:container, :booking, :kind, :start, :end, :reason, :by, :at)
        """,
        {
            "container": container_id,
            "booking": booking_id,
            "kind": charge_kind.value,
            "start": format_date(start),
            "end": format_date(end),
            "reason": reason,
            "by": created_by,
            "at": utc_now(),
        },
    )


def stops_for_clock(
    conn: sqlite3.Connection, *, container_id: int, booking_id: int, charge_kind: ChargeKind
) -> list[dict[str, Any]]:
    """Every stop recorded against one clock, earliest first."""
    return fetch_all(
        conn,
        """
        SELECT * FROM clock_stops
        WHERE container_id = :container AND booking_id = :booking AND charge_kind = :kind
        ORDER BY start_on, id
        """,
        {"container": container_id, "booking": booking_id, "kind": charge_kind.value},
    )
