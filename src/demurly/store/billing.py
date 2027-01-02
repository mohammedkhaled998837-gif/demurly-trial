"""Invoices, their lines, payments and allocations."""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.domain.dates import event_date, format_date, parse_date
from demurly.domain.identifiers import normalise_code, require_text
from demurly.specs.enums import InvoiceStatus
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all, fetch_one, find_one


def create_invoice(
    conn: sqlite3.Connection,
    *,
    number: str,
    customer_id: int,
    issued_on: str,
    due_on: str,
    subtotal_cents: int,
    discount_cents: int,
    vat_cents: int,
    total_cents: int,
    kind: str = "charges",
) -> int:
    """Insert an invoice header; lines follow in the same transaction."""
    cleaned = require_text(number, field="number", limit=32)
    if find_one(conn, "SELECT id FROM invoices WHERE number = :number", {"number": cleaned}):
        raise DemurlyError(ErrorCode.DUPLICATE, f"invoice {cleaned!r} exists", field="number")
    if min(subtotal_cents, discount_cents, vat_cents, total_cents) < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, "invoice money must not be negative", field="total"
        )
    if subtotal_cents - discount_cents + vat_cents != total_cents:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            "invoice total must equal subtotal minus discount plus VAT",
            field="total",
        )
    return execute(
        conn,
        """
        INSERT INTO invoices
            (number, customer_id, issued_on, due_on, status, subtotal_cents,
             discount_cents, vat_cents, total_cents, kind, created_at)
        VALUES (:number, :customer, :issued, :due, :status, :subtotal, :discount,
                :vat, :total, :kind, :at)
        """,
        {
            "number": cleaned,
            "customer": customer_id,
            "issued": format_date(event_date(issued_on, field="issued_on")),
            "due": format_date(parse_date(due_on, field="due_on")),
            "status": InvoiceStatus.ISSUED.value,
            "subtotal": subtotal_cents,
            "discount": discount_cents,
            "vat": vat_cents,
            "total": total_cents,
            "kind": kind,
            "at": utc_now(),
        },
    )


def insert_line(
    conn: sqlite3.Connection,
    *,
    invoice_id: int,
    period_id: int | None,
    description: str,
    quantity_days: int,
    unit_cents: int,
    amount_cents: int,
    source_invoice_id: int | None = None,
) -> int:
    """Insert one invoice line."""
    if quantity_days <= 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"a line needs at least one day; got {quantity_days}",
            field="quantity_days",
        )
    if unit_cents < 0 or amount_cents < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, "line money must not be negative", field="amount"
        )
    return execute(
        conn,
        """
        INSERT INTO invoice_lines
            (invoice_id, period_id, description, quantity_days, unit_cents, amount_cents,
             source_invoice_id)
        VALUES (:invoice, :period, :description, :days, :unit, :amount, :source)
        """,
        {
            "invoice": invoice_id,
            "period": period_id,
            "description": require_text(description, field="description"),
            "days": quantity_days,
            "unit": unit_cents,
            "amount": amount_cents,
            "source": source_invoice_id,
        },
    )


def get_invoice(conn: sqlite3.Connection, number: str) -> dict[str, Any]:
    """Fetch one invoice by number with its customer code."""
    cleaned = require_text(number, field="number", limit=32)
    return fetch_one(
        conn,
        """
        SELECT v.*, c.code AS customer_code FROM invoices v
        JOIN customers c ON c.id = v.customer_id
        WHERE v.number = :number
        """,
        {"number": cleaned},
        entity="invoice",
        key=number,
    )


def get_invoice_by_id(conn: sqlite3.Connection, invoice_id: int) -> dict[str, Any]:
    """Fetch one invoice by primary key."""
    return fetch_one(
        conn,
        "SELECT * FROM invoices WHERE id = :id",
        {"id": invoice_id},
        entity="invoice",
        key=invoice_id,
    )


def list_invoices(
    conn: sqlite3.Connection,
    *,
    status: InvoiceStatus | None = None,
    customer_code: str | None = None,
    kind: str | None = None,
) -> list[dict[str, Any]]:
    """Invoices newest first, filtered by status, customer and kind.

    The filters are bound parameters rather than assembled SQL: a null parameter
    means "no filter", so the statement is one fixed string whatever is asked.
    """
    return fetch_all(
        conn,
        """
        SELECT v.*, c.code AS customer_code FROM invoices v
        JOIN customers c ON c.id = v.customer_id
        WHERE (:status IS NULL OR v.status = :status)
          AND (:customer IS NULL OR c.code = :customer)
          AND (:kind IS NULL OR v.kind = :kind)
        ORDER BY v.issued_on DESC, v.number DESC
        """,
        {
            "status": None if status is None else status.value,
            "customer": (
                None if customer_code is None else normalise_code(customer_code, field="customer")
            ),
            "kind": kind,
        },
    )


def has_linked_corrections(conn: sqlite3.Connection, invoice: dict[str, Any]) -> bool:
    """Whether a move correction already changed this bill, which then cannot be voided."""
    changed = conn.execute(
        "SELECT 1 FROM bill_changes WHERE invoice_id=? AND subtotal_change!=0", (invoice["id"],)
    ).fetchone()
    return bool(invoice["corrects"]) or changed is not None


def lines_for_invoice(conn: sqlite3.Connection, invoice_id: int) -> list[dict[str, Any]]:
    """Lines of one invoice in insertion order."""
    return fetch_all(
        conn,
        """
        SELECT l.*, c.number AS container_number, p.charge_kind,
               coalesce((SELECT h.start_on FROM period_history h WHERE h.id=p.id
                  AND h.status='invoiced' AND h.changed_at>=v.created_at
                  ORDER BY h.rowid LIMIT 1),p.start_on) AS start_on,
               coalesce((SELECT h.end_on FROM period_history h WHERE h.id=p.id
                  AND h.status='invoiced' AND h.changed_at>=v.created_at
                  ORDER BY h.rowid LIMIT 1),p.end_on) AS end_on
        FROM invoice_lines l
        JOIN invoices v ON v.id=l.invoice_id
        LEFT JOIN charge_periods p ON p.id = l.period_id
        LEFT JOIN containers c ON c.id = p.container_id
        WHERE l.invoice_id = :id
        ORDER BY l.id
        """,
        {"id": invoice_id},
    )


def delete_lines(conn: sqlite3.Connection, invoice_id: int) -> int:
    """Remove an invoice's lines; used when the invoice is voided and rebuilt."""
    cursor = conn.execute("DELETE FROM invoice_lines WHERE invoice_id = :id", {"id": invoice_id})
    return int(cursor.rowcount)


def set_invoice_status(conn: sqlite3.Connection, invoice_id: int, status: InvoiceStatus) -> None:
    """Write an invoice status."""
    execute(
        conn,
        "UPDATE invoices SET status = :status WHERE id = :id",
        {"status": status.value, "id": invoice_id},
    )
