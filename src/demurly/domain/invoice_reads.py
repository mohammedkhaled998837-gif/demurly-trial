"""Reading an invoice back: the preview before it exists, the view after.

Kept apart from the issuing path so a clerk asking "what would this cost?" never
walks the code that claims periods and writes money.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from demurly.domain.balances import outstanding_cents
from demurly.domain.dates import add_days, days_between, format_date, parse_date
from demurly.domain.invoice_pricing import _price_everything
from demurly.domain.money import format_cents
from demurly.store import billing, invoice_balances, organisation, periods, receipts
from demurly.store.db import Database


@dataclass(frozen=True)
class InvoicePreview:
    """What an invoice would contain, before anything is written."""

    customer_code: str
    issued_on: str
    due_on: str
    subtotal_cents: int
    discount_cents: int
    vat_cents: int
    total_cents: int
    lines: list[dict[str, Any]]

    def as_dict(self) -> dict[str, Any]:
        """Flat machine-readable form."""
        return {
            "customer": self.customer_code,
            "issued_on": self.issued_on,
            "due_on": self.due_on,
            "subtotal": format_cents(self.subtotal_cents),
            "discount": format_cents(self.discount_cents),
            "vat": format_cents(self.vat_cents),
            "total": format_cents(self.total_cents),
            "lines": self.lines,
        }


def next_invoice_number(conn: Any, issued_on: str) -> str:
    """The next free ``INV-<year>-<sequence>`` number for the issue year."""
    year = parse_date(issued_on, field="issued_on").year
    prefix = f"INV-{year}-"
    row = conn.execute(
        """
        SELECT number FROM invoices
        WHERE number LIKE :prefix || '%'
        ORDER BY number DESC
        LIMIT 1
        """,
        {"prefix": prefix},
    ).fetchone()
    sequence = 1
    if row is not None:
        tail = str(row["number"])[len(prefix) :]
        sequence = int(tail) + 1 if tail.isdigit() else 1
    return f"{prefix}{sequence:05d}"


def _time_barred(
    conn: Any, customer: dict[str, Any], lines: list[dict[str, Any]], day: str
) -> list[dict[str, Any]]:
    """Periods whose claim window has already closed, worst first."""
    window = int(customer["claim_window_days"])
    if window <= 0:
        return []
    issued = parse_date(day, field="issued_on")
    barred: list[dict[str, Any]] = []
    for line in lines:
        period = periods.get_period(conn, int(line["period_id"]))
        closed_on = parse_date(period["end_on"], field="end_on")
        age = days_between(closed_on, issued)
        if age > window:
            barred.append(
                {
                    "period_id": int(period["id"]),
                    "closed_on": period["end_on"],
                    "days_since_close": age,
                    "claim_window_days": window,
                }
            )
    barred.sort(key=lambda item: item["days_since_close"], reverse=True)
    return barred


def preview_invoice(db: Database, *, customer_code: str, issued_on: str) -> InvoicePreview:
    """Show what an invoice would contain without writing or claiming anything."""
    conn = db.connection
    customer = organisation.get_customer(conn, customer_code)
    day = format_date(parse_date(issued_on, field="issued_on"))
    _, billable, subtotal, discount, vat, total = _price_everything(conn, customer)
    due_on = format_date(
        add_days(parse_date(day, field="issued_on"), int(customer["payment_terms_days"]))
    )
    return InvoicePreview(
        customer_code=str(customer["code"]),
        issued_on=day,
        due_on=due_on,
        subtotal_cents=subtotal,
        discount_cents=discount,
        vat_cents=vat,
        total_cents=total,
        lines=billable,
    )


def invoice_view(db: Database, number: str) -> dict[str, Any]:
    """One invoice with its lines, paid total and outstanding balance."""
    conn = db.connection
    invoice = billing.get_invoice(conn, number)
    paid = invoice_balances.paid_cents(conn, int(invoice["id"]))
    credited = receipts.credited_cents(conn, int(invoice["id"]))
    written = receipts.written_off_cents(conn, int(invoice["id"]))
    return {
        "invoice": invoice,
        "lines": billing.lines_for_invoice(conn, int(invoice["id"])),
        "credit_notes": receipts.credit_notes_for(conn, int(invoice["id"])),
        "write_offs": receipts.write_offs_for(conn, int(invoice["id"])),
        "paid_cents": paid,
        "credited_cents": credited,
        "written_off_cents": written,
        "outstanding_cents": outstanding_cents(
            {
                "total_cents": int(invoice["total_cents"]),
                "paid_cents": paid,
                "credited_cents": credited,
                "written_off_cents": written,
            }
        ),
    }
