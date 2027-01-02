"""Receipts: payments, their allocations, reversals and credit notes.

Every figure here is a sum over allocations, and a reversed receipt stops
counting without being deleted. Keeping those sums in one module means the rule
lives in one place instead of being repeated per report.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.domain.dates import event_date, format_date
from demurly.domain.identifiers import normalise_code, require_text
from demurly.specs.enums import PaymentMethod
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.adjustments import (
    credit_balance_cents,
    credit_notes_for,
    credited_cents,
    insert_credit_note,
    insert_write_off,
    open_credit_note,
    open_write_off,
    reverse_credit_note_row,
    reverse_write_off_row,
    settled_cents,
    write_offs_for,
    written_off_cents,
)
from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all, fetch_one, find_one


def insert_payment(
    conn: sqlite3.Connection,
    *,
    customer_id: int,
    received_on: str,
    amount_cents: int,
    method: PaymentMethod,
    reference: str,
) -> int:
    """Insert one payment receipt."""
    day = event_date(received_on, field="received_on").isoformat()
    reference = require_text(reference, field="reference", limit=64)
    previous = conn.execute(
        """SELECT p.id,r.reversed_on FROM payments p
        LEFT JOIN payment_reversals r ON r.payment_id=p.id
        WHERE p.customer_id=? AND p.reference=? ORDER BY p.id DESC LIMIT 1""",
        (customer_id, reference),
    ).fetchone()
    if previous and not previous["reversed_on"]:
        raise DemurlyError(
            ErrorCode.DUPLICATE,
            f"Reference {reference} already received. Use payment show --id {previous['id']}.",
            field="reference",
        )
    if previous and day < previous["reversed_on"]:
        raise DemurlyError(
            ErrorCode.INVALID_DATE,
            f"Reference {reference} was reversed on {previous['reversed_on']}. "
            f"Use payment record --received {previous['reversed_on']} for the replacement.",
            field="received_on",
        )
    if amount_cents <= 0:
        raise DemurlyError(ErrorCode.INVALID_VALUE, "a payment must be positive", field="amount")
    return execute(
        conn,
        """
        INSERT INTO payments (customer_id, received_on, amount_cents, method, reference, created_at)
        VALUES (:customer, :received, :amount, :method, :reference, :at)
        """,
        {
            "customer": customer_id,
            "received": day,
            "amount": amount_cents,
            "method": method.value,
            "reference": require_text(reference, field="reference", limit=64),
            "at": utc_now(),
        },
    )


def payment_with_reference(
    conn: sqlite3.Connection, *, customer_id: int, reference: str
) -> dict[str, Any] | None:
    """The receipt already recorded for a bank reference, if one still stands.

    A reversed receipt no longer counts as money, so the same reference arriving
    again - a transfer that bounced and was sent a second time - is a new receipt
    and not a duplicate of one the ledger already struck out.
    """
    return find_one(
        conn,
        """
        SELECT * FROM payments
        WHERE customer_id = :customer AND reference = :reference
          AND id NOT IN (SELECT payment_id FROM payment_reversals)
        """,
        {"customer": customer_id, "reference": reference},
    )


def insert_allocation(
    conn: sqlite3.Connection,
    *,
    payment_id: int,
    invoice_id: int,
    amount_cents: int,
    initial: bool = False,
) -> int:
    """Apply part of a payment to one invoice."""
    if amount_cents <= 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, "an allocation must be positive", field="amount"
        )
    return execute(
        conn,
        """
        INSERT INTO payment_allocations (payment_id, invoice_id, amount_cents, applied_on)
        VALUES (:payment, :invoice, :amount, coalesce(:day,
                (SELECT max(received_on,issued_on) FROM payments,invoices
                 WHERE payments.id=:payment AND invoices.id=:invoice)))
        """,
        {
            "payment": payment_id,
            "invoice": invoice_id,
            "amount": amount_cents,
            "day": None if initial else utc_now()[:10],
        },
    )


def get_payment(conn: sqlite3.Connection, payment_id: int) -> dict[str, Any]:
    """Fetch one payment with its customer code."""
    return fetch_one(
        conn,
        """
        SELECT p.*, c.code AS customer_code FROM payments p
        JOIN customers c ON c.id = p.customer_id
        WHERE p.id = :id
        """,
        {"id": payment_id},
        entity="payment",
        key=payment_id,
    )


def list_payments(
    conn: sqlite3.Connection,
    *,
    customer_code: str | None = None,
    unapplied_only: bool = False,
    reversed_only: bool = False,
) -> list[dict[str, Any]]:
    """Payments newest first, optionally for one customer, what still holds money, or returns."""
    if reversed_only:
        rows = fetch_all(
            conn,
            """
            SELECT p.*, c.code AS customer_code, r.reversed_on, r.reason AS reversal_reason
            FROM payments p
            JOIN customers c ON c.id = p.customer_id
            JOIN payment_reversals r ON r.payment_id = p.id
            ORDER BY r.reversed_on DESC, p.id DESC
            """,
        )
        if customer_code is None:
            return rows
        return [row for row in rows if str(row["customer_code"]) == customer_code.upper()]
    if unapplied_only:
        rows = fetch_all(
            conn,
            """
            SELECT p.*, c.code AS customer_code FROM payments p
            JOIN customers c ON c.id = p.customer_id
            WHERE NOT EXISTS (SELECT 1 FROM payment_reversals r WHERE r.payment_id = p.id)
              AND p.amount_cents > COALESCE(
                  (SELECT sum(a.amount_cents) FROM payment_allocations a
                   WHERE a.payment_id = p.id), 0)
            ORDER BY p.received_on DESC, p.id DESC
            """,
        )
        if customer_code is None:
            return rows
        return [row for row in rows if str(row["customer_code"]) == customer_code.upper()]
    if customer_code is None:
        return fetch_all(
            conn,
            """
            SELECT p.*, c.code AS customer_code FROM payments p
            JOIN customers c ON c.id = p.customer_id
            ORDER BY p.received_on DESC, p.id DESC
            """,
        )
    return fetch_all(
        conn,
        """
        SELECT p.*, c.code AS customer_code FROM payments p
        JOIN customers c ON c.id = p.customer_id
        WHERE c.code = :customer
        ORDER BY p.received_on DESC, p.id DESC
        """,
        {"customer": normalise_code(customer_code, field="customer")},
    )


def allocations_for_payment(conn: sqlite3.Connection, payment_id: int) -> list[dict[str, Any]]:
    """Allocations of one payment with the invoice numbers."""
    return fetch_all(
        conn,
        """
        SELECT a.*, v.number AS invoice_number FROM payment_allocations a
        JOIN invoices v ON v.id = a.invoice_id
        WHERE a.payment_id = :id
        ORDER BY a.id
        """,
        {"id": payment_id},
    )


def paying_receipts(conn: sqlite3.Connection, invoice_id: int) -> list[int]:
    """Receipts that still pay an invoice, oldest first."""
    return [
        int(row["payment_id"])
        for row in conn.execute(
            """SELECT DISTINCT payment_id FROM payment_allocations
            WHERE invoice_id=? AND payment_id NOT IN
            (SELECT payment_id FROM payment_reversals) ORDER BY payment_id""",
            (invoice_id,),
        )
    ]


def insert_payment_reversal(
    conn: sqlite3.Connection,
    *,
    payment_id: int,
    reversed_on: str,
    reason: str,
    created_by: str,
) -> int:
    """Record that a receipt was returned, keeping the receipt itself."""
    return execute(
        conn,
        """
        INSERT INTO payment_reversals (payment_id, reversed_on, reason, created_by, created_at)
        VALUES (:payment, :reversed, :reason, :by, :at)
        """,
        {
            "payment": payment_id,
            "reversed": format_date(event_date(reversed_on, field="reversed_on")),
            "reason": require_text(reason, field="reason", limit=500),
            "by": created_by,
            "at": utc_now(),
        },
    )


def reversal_for(conn: sqlite3.Connection, payment_id: int) -> dict[str, Any] | None:
    """The reversal recorded against a payment, if it was returned."""
    return find_one(
        conn,
        "SELECT * FROM payment_reversals WHERE payment_id = :id",
        {"id": payment_id},
    )


def unallocated_for_payment(conn: sqlite3.Connection, payment_id: int) -> int:
    """How much of one receipt is still sitting unallocated."""
    row = conn.execute(
        """
        SELECT COALESCE((SELECT amount_cents FROM payments WHERE id = :id), 0)
             - COALESCE((SELECT SUM(amount_cents) FROM payment_allocations
                         WHERE payment_id = :id), 0) AS free
        """,
        {"id": payment_id},
    ).fetchone()
    return int(row["free"]) if row is not None else 0


__all__ = [
    "allocations_for_payment",
    "credit_balance_cents",
    "credit_notes_for",
    "credited_cents",
    "insert_allocation",
    "insert_credit_note",
    "insert_payment",
    "insert_payment_reversal",
    "insert_write_off",
    "last_payment_by_invoice",
    "list_payments",
    "open_credit_note",
    "open_write_off",
    "paying_receipts",
    "payment_with_reference",
    "reversal_for",
    "reverse_credit_note_row",
    "reverse_write_off_row",
    "settled_cents",
    "unallocated_for_payment",
    "write_offs_for",
    "written_off_cents",
]


def last_payment_by_invoice(conn: sqlite3.Connection) -> dict[int, str]:
    """The day money last arrived against each invoice, ignoring reversed payments."""
    rows = fetch_all(
        conn,
        """
        SELECT a.invoice_id AS invoice_id, max(p.received_on) AS received_on
        FROM payment_allocations a
        JOIN payments p ON p.id = a.payment_id
        WHERE p.id NOT IN (SELECT payment_id FROM payment_reversals)
        GROUP BY a.invoice_id
        """,
    )
    return {int(row["invoice_id"]): str(row["received_on"]) for row in rows}


def drop_allocation(conn: sqlite3.Connection, *, allocation_id: int) -> None:
    """Remove one allocation, leaving the receipt itself in the ledger.

    Money that was put against the wrong invoice is a keying mistake, not a
    returned payment: the receipt still exists and still belongs to the customer,
    and only the line pointing it at the wrong bill goes.
    """
    release(conn, allocation_id)


def release(conn: sqlite3.Connection, allocation_id: int, amount: int | None = None) -> None:
    row = conn.execute("SELECT * FROM payment_allocations WHERE id=?", (allocation_id,)).fetchone()
    cents = amount if amount is not None else row["amount_cents"]
    conn.execute(
        """INSERT INTO released_allocations
        (payment_id,invoice_id,amount_cents,applied_on,released_on) VALUES (?,?,?,?,?)""",
        (row["payment_id"], row["invoice_id"], cents, row["applied_on"], utc_now()[:10]),
    )
    if row["amount_cents"] == cents:
        conn.execute("DELETE FROM payment_allocations WHERE id=?", (allocation_id,))
    else:
        conn.execute(
            "UPDATE payment_allocations SET amount_cents=amount_cents-? WHERE id=?",
            (cents, allocation_id),
        )
