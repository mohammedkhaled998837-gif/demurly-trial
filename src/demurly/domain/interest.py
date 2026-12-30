"""Late payment interest: what an overdue balance has cost by a given day.

Simple interest on the balance that is still open, counted from the due date to
the day asked about, on a 365-day year. The desk quotes the rate it agreed with
the customer; the figure is advisory - it is what the desk may claim, not an
invoice the ledger has raised.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from demurly.domain.balances import outstanding_cents
from demurly.domain.dates import add_days, days_between, format_date, parse_date
from demurly.domain.money import format_cents
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import invoice_balances, organisation, reports
from demurly.store.db import Database

DAYS_IN_YEAR = 365
CHARGED_KIND = "charges"


def late_interest(
    db: Database,
    *,
    as_of: str,
    annual_rate_bp: int | None = None,
    customer_code: str | None = None,
) -> dict[str, Any]:
    """Interest accrued on every overdue invoice, per invoice and in total.

    With no rate the rate each customer's contract carries applies, and a customer
    whose contract charges none contributes nothing - the report is a picture of
    what is actually owed, not of what a single rate would produce. With
    ``customer_code`` it answers for one account, which is what a controller asks
    before a call about the interest line on a statement.
    """
    if annual_rate_bp is not None:
        _check_rate(annual_rate_bp)
    day = parse_date(as_of, field="as_of")
    grace = _grace_periods(db)
    rates = _contracted_rates(db)
    rows = []
    total_balance = 0
    total_interest = 0
    wanted = None if customer_code is None else customer_code.strip().upper()
    for invoice in reports.open_invoices_with_paid(db.connection, as_of=day.isoformat()):
        if invoice["kind"] != CHARGED_KIND:
            continue
        code = str(invoice["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        rate = annual_rate_bp if annual_rate_bp is not None else rates.get(code, 0)
        if rate <= 0:
            continue
        balance = outstanding_cents(invoice)
        due_on = parse_date(invoice["due_on"], field="due_on")
        allowed = grace.get(code, 0)
        days_late = days_between(add_days(due_on, allowed), day)
        if balance <= 0 or days_late <= 0:
            continue
        interest = _interest_on(balance, rate, days_late)
        total_balance += balance
        total_interest += interest
        rows.append(
            {
                "invoice_id": int(invoice["id"]),
                "number": invoice["number"],
                "customer": code,
                "due_on": invoice["due_on"],
                "grace_days": allowed,
                "days_late": days_late,
                "rate": f"{rate / 100:.2f}%",
                "balance": format_cents(balance),
                "interest": format_cents(interest),
            }
        )
    rows.sort(key=lambda row: int(row["days_late"]), reverse=True)
    per_customer = _per_customer(db, rows, format_date(day))
    return {
        "customer": wanted,
        "customers": per_customer,
        "as_of": format_date(day),
        "rate": "per contract" if annual_rate_bp is None else f"{annual_rate_bp / 100:.2f}%",
        "basis_days": DAYS_IN_YEAR,
        "invoices": rows,
        "invoice_count": len(rows),
        "total_balance": format_cents(total_balance),
        "total_interest": format_cents(total_interest),
        "unbilled_interest": format_cents(sum(int(row["unbilled_cents"]) for row in per_customer)),
        "unbilled_interest_cents": sum(int(row["unbilled_cents"]) for row in per_customer),
    }


def _check_rate(annual_rate_bp: int) -> None:
    """Refuse a rate no desk would charge."""
    if annual_rate_bp <= 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            "an interest rate must be positive; a zero rate accrues nothing",
            field="rate",
        )
    if annual_rate_bp > 10_000:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            "an annual interest rate above 100% is not a rate this desk charges",
            field="rate",
        )


def _contracted_rates(db: Database) -> dict[str, int]:
    """The rate each customer's contract charges."""
    rows = db.connection.execute("SELECT code, interest_bp FROM customers").fetchall()
    return {str(row["code"]): int(row["interest_bp"]) for row in rows}


def _grace_periods(db: Database) -> dict[str, int]:
    """How long each customer may run late before interest starts."""
    rows = db.connection.execute("SELECT code, interest_grace_days FROM customers").fetchall()
    return {str(row["code"]): int(row["interest_grace_days"]) for row in rows}


def _per_customer(db: Database, rows: list[dict[str, Any]], as_of: str) -> list[dict[str, Any]]:
    """What each customer owes in interest, how much of it is already billed."""
    accrued: dict[str, int] = {}
    for row in rows:
        accrued[row["customer"]] = accrued.get(row["customer"], 0) + _cents(row["interest"])
    conn = db.connection
    summary = []
    for code, total in sorted(accrued.items()):
        customer = organisation.get_customer(conn, code)
        billed = invoice_balances.billed_interest_cents(
            conn, customer_id=int(customer["id"]), as_of=as_of
        )
        summary.append(
            {
                "customer": code,
                "accrued": format_cents(total),
                "billed": format_cents(billed),
                "unbilled": format_cents(max(0, total - billed)),
                "unbilled_cents": max(0, total - billed),
            }
        )
    return summary


def _cents(amount: str) -> int:
    """Read a formatted amount back as integer cents."""
    whole, _, part = amount.partition(".")
    return int(whole) * 100 + int((part + "00")[:2])


def _interest_on(balance_cents: int, annual_rate_bp: int, days_late: int) -> int:
    """Simple interest, rounded to the cent the way a statement would show it."""
    raw = Decimal(balance_cents) * Decimal(annual_rate_bp) * Decimal(days_late)
    raw = raw / Decimal(10_000 * DAYS_IN_YEAR)
    return int(raw.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
