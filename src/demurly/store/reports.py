"""Set-based report queries.

Every report is one statement with bound parameters: no per-row queries, no
whole-table loads into Python, and no assembled SQL beyond the closed filters
declared here.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.store import fragments
from demurly.store.gauges import counters, money_gauges, overdue_invoices
from demurly.store.query import fetch_all


def billable_periods_for_customer_all(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every closed period no invoice has claimed, with the customer code.

    The customer-scoped version prices one invoice; this one answers the question
    a credit controller asks: what is still unbilled, and for whom.
    """
    return fetch_all(
        conn,
        """
        SELECT p.*, c.number AS container_number, b.code AS booking_code,
               t.code AS type_code, cu.code AS customer_code,
               COALESCE((SELECT SUM(d.waiver_cents) FROM disputes d
                         WHERE d.period_id = p.id AND d.status = 'upheld'), 0)
             + COALESCE((SELECT SUM(w.amount_cents) FROM period_waivers w
                         WHERE w.period_id = p.id), 0) AS waiver_cents
        FROM charge_periods p
        JOIN bookings b ON b.id = p.booking_id
        JOIN customers cu ON cu.id = b.customer_id
        JOIN containers c ON c.id = p.container_id
        JOIN container_types t ON t.id = c.type_id
        WHERE p.status = 'closed'
          AND NOT EXISTS (
              SELECT 1 FROM invoice_lines l WHERE l.period_id = p.id
          )
        ORDER BY p.end_on, p.id
        """,
    )


def billable_periods_for_customer(
    conn: sqlite3.Connection, customer_id: int
) -> list[dict[str, Any]]:
    """Closed periods of a customer that no invoice line has claimed yet."""
    return fetch_all(
        conn,
        """
        SELECT p.*, c.number AS container_number, b.code AS booking_code,
               t.code AS type_code,
               COALESCE((SELECT SUM(d.waiver_cents) FROM disputes d
                         WHERE d.period_id = p.id AND d.status = 'upheld'), 0)
             + COALESCE((SELECT SUM(w.amount_cents) FROM period_waivers w
                         WHERE w.period_id = p.id), 0) AS waiver_cents
        FROM charge_periods p
        JOIN bookings b ON b.id = p.booking_id
        JOIN containers c ON c.id = p.container_id
        JOIN container_types t ON t.id = c.type_id
        WHERE b.customer_id = :customer
          AND p.status = 'closed'
          AND NOT EXISTS (
              SELECT 1 FROM invoice_lines l
              JOIN invoices v ON v.id = l.invoice_id
              WHERE l.period_id = p.id AND v.status <> 'void'
          )
        ORDER BY p.start_on, p.id
        """,
        {"customer": customer_id},
    )


_OPEN_INVOICES = fragments.compose(
    """
    SELECT v.id, v.number, v.customer_id, c.code AS customer_code, v.issued_on,
           v.due_on, v.status, v.kind, v.total_cents,
           """,
    fragments.PAID_CENTS_AS_OF,
    """ AS paid_cents,
           """,
    fragments.CREDITED_CENTS_AS_OF,
    """ AS credited_cents,
           """,
    fragments.WRITTEN_OFF_CENTS_AS_OF,
    """ AS written_off_cents
    FROM invoices v
    JOIN customers c ON c.id = v.customer_id
    WHERE v.status <> 'void' AND v.issued_on <= :as_of
    ORDER BY v.due_on, v.number
    """,
)


def open_invoices_with_paid(conn: sqlite3.Connection, *, as_of: str) -> list[dict[str, Any]]:
    """Non-void invoices with the money that had arrived against them by a date."""
    return fetch_all(
        conn,
        _OPEN_INVOICES,
        {"as_of": as_of},
    )


def revenue_by_month(
    conn: sqlite3.Connection,
    *,
    customer_code: str | None = None,
    start_on: str | None = None,
    end_on: str | None = None,
) -> list[dict[str, Any]]:
    """Issued invoice totals by calendar month, optionally for one customer or window."""
    return fetch_all(
        conn,
        """
        SELECT substr(i.issued_on, 1, 7) AS month,
               count(*) AS invoices,
               sum(i.subtotal_cents) AS subtotal_cents,
               sum(i.discount_cents) AS discount_cents,
               sum(i.total_cents) AS total_cents
        FROM invoices i
        JOIN customers cu ON cu.id = i.customer_id
        WHERE i.status <> 'void'
          AND (:customer IS NULL OR cu.code = :customer)
          AND (:start IS NULL OR i.issued_on >= :start)
          AND (:end IS NULL OR i.issued_on <= :end)
        GROUP BY month
        ORDER BY month
        """,
        {"customer": customer_code, "start": start_on, "end": end_on},
    )


def revenue_by_customer(
    conn: sqlite3.Connection, *, start_on: str | None = None, end_on: str | None = None
) -> list[dict[str, Any]]:
    """Issued invoice totals per customer, optionally for a window."""
    return fetch_all(
        conn,
        """
        SELECT cu.code AS customer_code,
               count(*) AS invoices,
               sum(i.total_cents) AS total_cents
        FROM invoices i
        JOIN customers cu ON cu.id = i.customer_id
        WHERE i.status <> 'void'
          AND (:start IS NULL OR i.issued_on >= :start)
          AND (:end IS NULL OR i.issued_on <= :end)
        GROUP BY cu.code
        ORDER BY total_cents DESC
        """,
        {"start": start_on, "end": end_on},
    )


def revenue_by_kind(
    conn: sqlite3.Connection,
    *,
    customer_code: str | None = None,
    start_on: str | None = None,
    end_on: str | None = None,
) -> list[dict[str, Any]]:
    """Issued invoice lines by the charge kind they bill, optionally for a window."""
    return fetch_all(
        conn,
        """
        SELECT p.charge_kind AS charge_kind,
               count(DISTINCT i.id) AS invoices,
               sum(l.amount_cents) AS amount_cents
        FROM invoice_lines l
        JOIN invoices i ON i.id = l.invoice_id
        JOIN charge_periods p ON p.id = l.period_id
        JOIN customers cu ON cu.id = i.customer_id
        WHERE i.status <> 'void'
          AND l.period_id IS NOT NULL
          AND (:customer IS NULL OR cu.code = :customer)
          AND (:start IS NULL OR i.issued_on >= :start)
          AND (:end IS NULL OR i.issued_on <= :end)
        GROUP BY p.charge_kind
        ORDER BY amount_cents DESC
        """,
        {"customer": customer_code, "start": start_on, "end": end_on},
    )


def dispute_statistics(
    conn: sqlite3.Connection, *, customer_code: str | None = None
) -> list[dict[str, Any]]:
    """Dispute counts and waived money per status, optionally for one customer."""
    return fetch_all(
        conn,
        """
        SELECT d.status, count(*) AS disputes, sum(d.waiver_cents) AS waived_cents
        FROM disputes d
        JOIN charge_periods p ON p.id = d.period_id
        JOIN bookings b ON b.id = p.booking_id
        JOIN customers cu ON cu.id = b.customer_id
        WHERE (:customer IS NULL OR cu.code = :customer)
        GROUP BY d.status
        ORDER BY d.status
        """,
        {"customer": customer_code},
    )


__all__ = [
    "billable_periods_for_customer",
    "billable_periods_for_customer_all",
    "counters",
    "dispute_statistics",
    "money_gauges",
    "open_invoices_with_paid",
    "overdue_invoices",
    "revenue_by_month",
]
