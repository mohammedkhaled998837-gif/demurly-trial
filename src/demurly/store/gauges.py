"""The counters and money gauges the metrics endpoint exports."""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.store import fragments
from demurly.store.query import fetch_all

_OVERDUE = fragments.compose(
    """
    SELECT v.id AS invoice_id, v.number, c.code AS customer_code, v.issued_on, v.due_on,
           v.total_cents,
           """,
    fragments.PAID_CENTS_AS_OF,
    """ AS paid_cents,
           """,
    fragments.CREDITED_CENTS_AS_OF,
    """ AS credited_cents,
           """,
    fragments.WRITTEN_OFF_CENTS_AS_OF,
    """ AS written_off_cents,
           CAST(julianday(:as_of) - julianday(v.due_on) AS INTEGER) AS days_late
    FROM invoices v
    JOIN customers c ON c.id = v.customer_id
    WHERE v.status <> 'void'
      AND v.due_on < :as_of
      AND """,
    fragments.BALANCE_CENTS_AS_OF,
    """ < v.total_cents
    ORDER BY v.due_on, v.number
    """,
)


def overdue_invoices(conn: sqlite3.Connection, *, as_of: str) -> list[dict[str, Any]]:
    """Non-void invoices past their due date that still carry a balance."""
    return fetch_all(
        conn,
        _OVERDUE,
        {"as_of": as_of},
    )


def counters(conn: sqlite3.Connection, *, as_of: str) -> dict[str, int]:
    """Headline counts for the metrics export, one query per counter family."""
    row = conn.execute(
        """
        SELECT
            (SELECT count(*) FROM containers WHERE status <> 'retired') AS containers_in_service,
            (SELECT count(*) FROM containers) AS containers_total,
            (SELECT count(*) FROM bookings WHERE status = 'open') AS bookings_open,
            (SELECT count(*) FROM charge_periods WHERE status = 'closed')
                AS periods_awaiting_invoice,
            (SELECT count(*) FROM charge_periods WHERE status = 'disputed')
                AS periods_disputed,
            (SELECT count(*) FROM disputes WHERE status = 'open') AS disputes_open,
            COALESCE((SELECT max(CAST(julianday(:as_of) - julianday(opened_on) AS INTEGER))
                      FROM disputes WHERE status = 'open'), 0) AS dispute_oldest_days,
            (SELECT count(*) FROM invoices WHERE status IN ('issued', 'partially_paid'))
                AS invoices_open,
            (SELECT count(*) FROM charge_periods WHERE status = 'no_charge')
                AS periods_no_charge,
            (SELECT count(*) FROM containers WHERE status = 'retired') AS containers_retired
        """,
        {"as_of": as_of},
    ).fetchone()
    if row is None:
        return {}
    return {name: int(value) for name, value in zip(row.keys(), tuple(row), strict=True)}


def money_gauges(conn: sqlite3.Connection) -> dict[str, int]:
    """Money totals in cents for the metrics export."""
    row = conn.execute(
        """
        SELECT
            COALESCE((SELECT sum(total_cents) FROM invoices WHERE status <> 'void'), 0)
                AS invoiced_cents,
            COALESCE((SELECT sum(a.amount_cents) FROM payment_allocations a
                      WHERE a.payment_id NOT IN
                            (SELECT payment_id FROM payment_reversals)), 0) AS paid_cents,
            COALESCE((SELECT sum(amount_cents) FROM charge_periods
                      WHERE status = 'closed'), 0) AS unbilled_cents
        """
    ).fetchone()
    if row is None:
        return {}
    return {name: int(value) for name, value in zip(row.keys(), tuple(row), strict=True)}


_LATE = fragments.compose(
    """
    SELECT count(*) AS credit_late_invoices,
           COALESCE(sum(v.total_cents - (""",
    fragments.BALANCE_CENTS_AS_OF,
    """)), 0) AS credit_late_cents
    FROM invoices v
    WHERE v.status <> 'void'
      AND v.due_on <= date(:as_of, '-60 day')
      AND v.total_cents > (""",
    fragments.BALANCE_CENTS_AS_OF,
    """)
    """,
)


_PROMISES = """
    SELECT
        (SELECT count(*) FROM payment_promises
         WHERE kept_on IS NULL AND broken_on IS NULL) AS promises_standing,
        (SELECT count(*) FROM payment_promises
         WHERE kept_on IS NULL AND broken_on IS NULL AND promised_on < :as_of)
            AS promises_late,
        COALESCE((SELECT sum(amount_cents) FROM payment_promises
                  WHERE kept_on IS NULL AND broken_on IS NULL), 0) AS promised_cents,
        (SELECT count(*) FROM payment_promises WHERE broken_on IS NOT NULL)
            AS promises_broken,
        (SELECT count(*) FROM payment_promises
         WHERE kept_on IS NULL AND broken_on IS NULL
           AND promised_on <= date(:as_of, '-90 day')) AS promises_late_90,
        (SELECT count(*) FROM promise_chases c
         JOIN payment_promises p ON p.id = c.promise_id
         WHERE c.next_on IS NOT NULL AND c.next_on <= :as_of
           AND p.kept_on IS NULL AND p.broken_on IS NULL) AS chases_due
"""


def credit_gauges(conn: sqlite3.Connection, *, as_of: str) -> dict[str, int]:
    """The credit figures a dashboard should page on.

    A stopped account and money past sixty days are the two numbers that move
    before a bad debt does, so they belong on the same scrape as the operational
    counters rather than in a report somebody remembers to run.
    """
    held = conn.execute(
        """
        SELECT
            (SELECT count(*) FROM credit_holds WHERE released_on IS NULL)
                AS credit_holds_open,
            COALESCE((
                SELECT max(CAST(julianday(:as_of) - julianday(placed_on) AS INTEGER))
                FROM credit_holds WHERE released_on IS NULL
            ), 0) AS credit_hold_oldest_days
        """,
        {"as_of": as_of},
    ).fetchone()
    late = conn.execute(_LATE, {"as_of": as_of}).fetchone()
    promises = conn.execute(_PROMISES, {"as_of": as_of}).fetchone()
    values: dict[str, int] = {}
    for row in (held, late, promises):
        if row is None:
            continue
        values.update(
            {name: int(value) for name, value in zip(row.keys(), tuple(row), strict=True)}
        )
    return values


__all__ = ["counters", "credit_gauges", "money_gauges", "overdue_invoices"]
