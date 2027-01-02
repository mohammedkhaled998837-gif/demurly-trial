"""Goodwill waivers on a period, decided by the desk rather than claimed by a customer.

A dispute is the customer saying the charge is wrong. A waiver is the desk saying
the charge stands and it will not collect all of it: a goodwill gesture, a
service failure, a relationship worth more than the money. Keeping them apart
means a dispute report still means what it says.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.domain.dates import event_date, format_date
from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all


def insert_waiver(
    conn: sqlite3.Connection,
    *,
    period_id: int,
    waived_on: str,
    amount_cents: int,
    reason: str,
    created_by: str,
) -> int:
    """Record a goodwill waiver against one period."""
    return execute(
        conn,
        """
        INSERT INTO period_waivers
            (period_id, waived_on, amount_cents, reason, created_by, created_at)
        VALUES (:period, :waived, :amount, :reason, :by, :at)
        """,
        {
            "period": period_id,
            "waived": format_date(event_date(waived_on, field="waived_on")),
            "amount": amount_cents,
            "reason": reason,
            "by": created_by,
            "at": utc_now(),
        },
    )


def waived_cents_for_period(conn: sqlite3.Connection, period_id: int) -> int:
    """Goodwill waived against one period, in cents."""
    row = conn.execute(
        "SELECT COALESCE(SUM(amount_cents), 0) AS waived FROM period_waivers WHERE period_id = :id",
        {"id": period_id},
    ).fetchone()
    return int(row["waived"]) if row is not None else 0


def forgiven_cents(conn: sqlite3.Connection, period_id: int) -> int:
    """What a clock no longer charges: goodwill, and disputes decided for the customer."""
    row = conn.execute(
        """SELECT coalesce(sum(waiver_cents), 0) AS upheld FROM disputes
        WHERE period_id=? AND status='upheld'""",
        (period_id,),
    ).fetchone()
    return int(row["upheld"]) + waived_cents_for_period(conn, period_id)


def waivers_for_period(conn: sqlite3.Connection, period_id: int) -> list[dict[str, Any]]:
    """Every goodwill waiver recorded against one period, oldest first."""
    return fetch_all(
        conn,
        "SELECT * FROM period_waivers WHERE period_id = :id ORDER BY waived_on, id",
        {"id": period_id},
    )
