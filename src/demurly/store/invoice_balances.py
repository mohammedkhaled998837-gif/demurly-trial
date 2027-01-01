"""What an invoice is still worth: paid, open, outstanding, billed interest.

These read the money side of an invoice rather than its content, so they sit
apart from the module that writes it down.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.store.query import fetch_all, find_one


def paid_cents(conn: sqlite3.Connection, invoice_id: int) -> int:
    """Sum of allocations applied to one invoice."""
    row = conn.execute(
        """
        SELECT COALESCE(SUM(a.amount_cents), 0) AS paid
        FROM payment_allocations a
        WHERE a.invoice_id = :id
          AND a.payment_id NOT IN (SELECT payment_id FROM payment_reversals)
        """,
        {"id": invoice_id},
    ).fetchone()
    return int(row["paid"]) if row is not None else 0


def open_invoices_for_customer(conn: sqlite3.Connection, customer_id: int) -> list[dict[str, Any]]:
    """Issued or partially paid invoices, oldest due date first."""
    return fetch_all(
        conn,
        """
        SELECT v.*, COALESCE((SELECT SUM(a.amount_cents) FROM payment_allocations a
                              WHERE a.invoice_id = v.id
                                AND a.payment_id NOT IN
                                    (SELECT payment_id FROM payment_reversals)), 0)
                   AS paid_cents,
               COALESCE((SELECT SUM(c.amount_cents) FROM credit_notes c
                         WHERE c.invoice_id = v.id AND c.reversed_on IS NULL), 0)
                   AS credited_cents,
               COALESCE((SELECT SUM(w.amount_cents) FROM write_offs w
                         WHERE w.invoice_id = v.id AND w.reversed_on IS NULL), 0)
                   AS written_off_cents
        FROM invoices v
        WHERE v.customer_id = :customer
          AND v.status IN ('issued', 'partially_paid')
        ORDER BY v.due_on, v.number
        """,
        {"customer": customer_id},
    )


def oldest_open_invoice(conn: sqlite3.Connection, customer_id: int) -> dict[str, Any] | None:
    """The customer's open invoice that fell due first, or nothing when none is open."""
    for row in open_invoices_for_customer(conn, customer_id):
        due = (
            int(row["total_cents"])
            - int(row["paid_cents"])
            - int(row["credited_cents"])
            - int(row["written_off_cents"])
        )
        if due > 0:
            return row
    return None


def outstanding_cents(conn: sqlite3.Connection, customer_id: int) -> int:
    """Everything a customer still owes on non-void invoices."""
    row = conn.execute(
        """
        SELECT COALESCE(SUM(v.total_cents), 0)
             - COALESCE((SELECT SUM(a.amount_cents) FROM payment_allocations a
                         JOIN invoices i ON i.id = a.invoice_id
                         WHERE i.customer_id = :customer AND i.status <> 'void'
                           AND a.payment_id NOT IN
                               (SELECT payment_id FROM payment_reversals)), 0)
             - COALESCE((SELECT SUM(c.amount_cents) FROM credit_notes c
                         JOIN invoices i ON i.id = c.invoice_id
                         WHERE i.customer_id = :customer AND i.status <> 'void'
                           AND c.reversed_on IS NULL), 0)
             - COALESCE((SELECT SUM(w.amount_cents) FROM write_offs w
                         JOIN invoices i ON i.id = w.invoice_id
                         WHERE i.customer_id = :customer AND i.status <> 'void'
                           AND w.reversed_on IS NULL), 0) AS due
        FROM invoices v
        WHERE v.customer_id = :customer AND v.status <> 'void'
        """,
        {"customer": customer_id},
    ).fetchone()
    return int(row["due"]) if row is not None else 0


def invoice_of_kind_on(
    conn: sqlite3.Connection, *, customer_id: int, kind: str, issued_on: str
) -> dict[str, Any] | None:
    """The invoice of one kind a customer already has on a day, if any."""
    return find_one(
        conn,
        """
        SELECT * FROM invoices
        WHERE customer_id = :customer AND kind = :kind
          AND coalesce(interest_through,issued_on) = :issued
          AND status <> 'void'
        """,
        {"customer": customer_id, "kind": kind, "issued": issued_on},
    )


def billed_interest_cents(conn: sqlite3.Connection, *, customer_id: int, as_of: str) -> int:
    """Interest already billed to a customer, up to and including a day."""
    row = find_one(
        conn,
        """
        SELECT COALESCE(sum(subtotal_cents), 0) AS billed FROM invoices
        WHERE customer_id = :customer AND kind = :kind AND (status <> 'void' OR voided_on>:as_of)
          AND issued_on <= :as_of
        """,
        {"customer": customer_id, "kind": "interest", "as_of": as_of},
    )
    return 0 if row is None else int(row["billed"])
