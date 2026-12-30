"""What an invoice still owes, in one place.

A balance is the invoice total less the money received, the credit notes raised
against it and the part a manager wrote off. The same rule is asked for by
ageing, overdue, statements, the payment allocator and the customer total, and
when the three terms were spelled out per report one of them forgot write-offs.
Every caller asks here instead, and the SQL reports use
``store.fragments.BALANCE_CENTS``, which names the same three terms.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from demurly.specs.enums import InvoiceStatus
from demurly.store import fragments
from demurly.store.db import Database


def _term(row: Mapping[str, Any], key: str) -> int:
    """One money column of a row, zero when the query did not select it."""
    try:
        return int(row[key] or 0)
    except (KeyError, IndexError):
        return 0


def outstanding_cents(row: Mapping[str, Any]) -> int:
    """The money an invoice still owes: total less paid, credited and written off."""
    return (
        _term(row, "total_cents")
        - _term(row, "paid_cents")
        - _term(row, "credited_cents")
        - _term(row, "written_off_cents")
    )


def invoice_due_cents(conn: Any, invoice_id: int) -> int:
    """One invoice's balance, read from the ledger with the shared fragments."""
    row = conn.execute(
        fragments.compose(
            "SELECT v.total_cents, ",
            fragments.PAID_CENTS,
            " AS paid_cents, ",
            fragments.CREDITED_CENTS,
            " AS credited_cents, ",
            fragments.WRITTEN_OFF_CENTS,
            " AS written_off_cents, v.status FROM invoices v WHERE v.id = :id",
        ),
        {"id": invoice_id},
    ).fetchone()
    if row is None:
        return 0
    return outstanding_cents(row)


def terms_as_of(conn: Any, invoice_id: int, *, as_of: str) -> dict[str, int]:
    """One invoice's money as it stood on a date, not as it stands now."""
    row = conn.execute(
        fragments.compose(
            "SELECT v.total_cents, ",
            fragments.PAID_CENTS_AS_OF,
            " AS paid_cents, ",
            fragments.CREDITED_CENTS_AS_OF,
            " AS credited_cents, ",
            fragments.WRITTEN_OFF_CENTS_AS_OF,
            " AS written_off_cents FROM invoices v WHERE v.id = :id",
        ),
        {"id": invoice_id, "as_of": as_of},
    ).fetchone()
    if row is None:
        return {"total_cents": 0, "paid_cents": 0, "credited_cents": 0, "written_off_cents": 0}
    return {
        "total_cents": int(row["total_cents"]),
        "paid_cents": int(row["paid_cents"]),
        "credited_cents": int(row["credited_cents"]),
        "written_off_cents": int(row["written_off_cents"]),
    }


def open_invoice_ids(db: Database, *, customer_id: int) -> list[int]:
    """Non-void invoices of one customer that still carry a balance."""
    rows = db.connection.execute(
        fragments.compose(
            "SELECT v.id, v.total_cents, ",
            fragments.PAID_CENTS,
            " AS paid_cents, ",
            fragments.CREDITED_CENTS,
            " AS credited_cents, ",
            fragments.WRITTEN_OFF_CENTS,
            " AS written_off_cents FROM invoices v",
            " WHERE v.customer_id = :customer AND v.status <> :void",
            " ORDER BY v.due_on, v.number",
        ),
        {"customer": customer_id, "void": InvoiceStatus.VOID.value},
    ).fetchall()
    return [int(row["id"]) for row in rows if outstanding_cents(row) > 0]
