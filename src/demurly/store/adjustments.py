"""Credit notes, write-offs and the credit balance they leave."""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.domain.dates import event_date, format_date
from demurly.domain.identifiers import require_text
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import invoice_balances
from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all, find_one


def insert_credit_note(
    conn: sqlite3.Connection,
    *,
    invoice_id: int,
    issued_on: str,
    amount_cents: int,
    reason: str,
    created_by: str,
) -> int:
    """Record a credit against an invoice."""
    if amount_cents <= 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, "a credit note must be positive", field="amount"
        )
    return execute(
        conn,
        """
        INSERT INTO credit_notes
            (invoice_id, issued_on, amount_cents, reason, created_by, created_at)
        VALUES (:invoice, :issued, :amount, :reason, :by, :at)
        """,
        {
            "invoice": invoice_id,
            "issued": format_date(event_date(issued_on, field="issued_on")),
            "amount": amount_cents,
            "reason": require_text(reason, field="reason", limit=500),
            "by": require_text(created_by, field="actor"),
            "at": utc_now(),
        },
    )


def standing_twin(
    conn: sqlite3.Connection, *, invoice_id: int, issued_on: str, amount_cents: int, reason: str
) -> int | None:
    """A typed credit note that still counts and says exactly the same thing."""
    row = conn.execute(
        """SELECT id FROM credit_notes WHERE invoice_id=? AND issued_on=? AND amount_cents=?
        AND reason=? AND reversed_on IS NULL AND correction_vat IS NULL ORDER BY id""",
        (invoice_id, format_date(event_date(issued_on, field="issued_on")), amount_cents, reason),
    ).fetchone()
    return None if row is None else int(row["id"])


def credited_cents(conn: sqlite3.Connection, invoice_id: int) -> int:
    """Sum of credit notes raised against one invoice."""
    row = conn.execute(
        """
        SELECT COALESCE(SUM(amount_cents), 0) AS credited
        FROM credit_notes WHERE invoice_id = :id AND reversed_on IS NULL
        """,
        {"id": invoice_id},
    ).fetchone()
    return int(row["credited"]) if row is not None else 0


def credit_notes_for(conn: sqlite3.Connection, invoice_id: int) -> list[dict[str, Any]]:
    """Credit notes of one invoice in issue order."""
    return fetch_all(
        conn,
        """
        SELECT issued_on, amount_cents, reason, created_by, reversed_on, reversal_reason
        FROM credit_notes WHERE invoice_id = :id ORDER BY issued_on, id
        """,
        {"id": invoice_id},
    )


def settled_cents(conn: sqlite3.Connection, invoice_id: int) -> int:
    """Money, credit and write-off that has settled an invoice."""
    return (
        invoice_balances.paid_cents(conn, invoice_id)
        + credited_cents(conn, invoice_id)
        + written_off_cents(conn, invoice_id)
    )


def insert_write_off(
    conn: sqlite3.Connection,
    *,
    invoice_id: int,
    written_on: str,
    amount_cents: int,
    reason: str,
    created_by: str,
) -> int:
    """Record a balance the desk has given up collecting."""
    if amount_cents <= 0:
        raise DemurlyError(ErrorCode.INVALID_VALUE, "a write-off must be positive", field="amount")
    return execute(
        conn,
        """
        INSERT INTO write_offs
            (invoice_id, written_on, amount_cents, reason, created_by, created_at)
        VALUES (:invoice, :written, :amount, :reason, :by, :at)
        """,
        {
            "invoice": invoice_id,
            "written": format_date(event_date(written_on, field="written_on")),
            "amount": amount_cents,
            "reason": require_text(reason, field="reason", limit=500),
            "by": created_by,
            "at": utc_now(),
        },
    )


def reverse_credit_note_row(
    conn: sqlite3.Connection, *, note_id: int, reversed_on: str, reason: str
) -> None:
    """Mark one credit note as withdrawn; the row and its reason stay."""
    execute(
        conn,
        """
        UPDATE credit_notes SET reversed_on = :on, reversal_reason = :reason
        WHERE id = :id AND reversed_on IS NULL
        """,
        {
            "id": note_id,
            "on": format_date(event_date(reversed_on, field="reversed_on")),
            "reason": require_text(reason, field="reason", limit=500),
        },
    )


def reverse_write_off_row(
    conn: sqlite3.Connection, *, write_off_id: int, reversed_on: str, reason: str
) -> None:
    """Mark one write-off as withdrawn; the row and its reason stay."""
    execute(
        conn,
        """
        UPDATE write_offs SET reversed_on = :on, reversal_reason = :reason
        WHERE id = :id AND reversed_on IS NULL
        """,
        {
            "id": write_off_id,
            "on": format_date(event_date(reversed_on, field="reversed_on")),
            "reason": require_text(reason, field="reason", limit=500),
        },
    )


def open_credit_note(conn: sqlite3.Connection, invoice_id: int) -> dict[str, Any] | None:
    """The newest credit note on an invoice that has not been withdrawn."""
    return find_one(
        conn,
        """
        SELECT * FROM credit_notes
        WHERE invoice_id = :id AND reversed_on IS NULL AND correction_vat IS NULL
        ORDER BY issued_on DESC, id DESC LIMIT 1
        """,
        {"id": invoice_id},
    )


def open_write_off(conn: sqlite3.Connection, invoice_id: int) -> dict[str, Any] | None:
    """The newest write-off on an invoice that has not been withdrawn."""
    return find_one(
        conn,
        """
        SELECT * FROM write_offs
        WHERE invoice_id = :id AND reversed_on IS NULL
        ORDER BY written_on DESC, id DESC LIMIT 1
        """,
        {"id": invoice_id},
    )


def written_off_cents(conn: sqlite3.Connection, invoice_id: int) -> int:
    """What has been written off against one invoice."""
    row = conn.execute(
        """
        SELECT COALESCE(SUM(amount_cents), 0) AS written
        FROM write_offs WHERE invoice_id = :id AND reversed_on IS NULL
        """,
        {"id": invoice_id},
    ).fetchone()
    return int(row["written"]) if row is not None else 0


def write_offs_for(conn: sqlite3.Connection, invoice_id: int) -> list[dict[str, Any]]:
    """Every write-off recorded against one invoice, oldest first."""
    return fetch_all(
        conn,
        "SELECT * FROM write_offs WHERE invoice_id = :id ORDER BY written_on, id",
        {"id": invoice_id},
    )


def credit_balance_cents(conn: sqlite3.Connection, customer_id: int) -> int:
    """Money held on account: receipts that have not been allocated to an invoice.

    A receipt with no allocation is a deposit; the desk holds it until an invoice
    needs it. Reversed receipts do not count towards the balance.
    """
    row = conn.execute(
        """
        SELECT
            COALESCE((SELECT SUM(p.amount_cents) FROM payments p
                      WHERE p.customer_id = :customer
                        AND p.id NOT IN (SELECT payment_id FROM payment_reversals)), 0)
          - COALESCE((SELECT SUM(a.amount_cents) FROM payment_allocations a
                      JOIN payments p ON p.id = a.payment_id
                      WHERE p.customer_id = :customer
                        AND a.payment_id NOT IN (SELECT payment_id FROM payment_reversals)), 0)
            AS credit
        """,
        {"customer": customer_id},
    ).fetchone()
    return int(row["credit"]) if row is not None else 0
