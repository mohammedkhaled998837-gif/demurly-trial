"""Invoices the money did not finish paying.

A part-paid invoice is the quietest account on the book. It is not overdue enough
to page anyone, it is not unbilled, and its balance is too small to argue about
on its own, so it sits there while the customer considers the matter closed. This
report lists the invoices where money arrived and stopped short, how long ago it
stopped, and whether anything is promised against the gap.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.balances import outstanding_cents
from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.money import format_cents
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import promises as promises_store
from demurly.store import receipts
from demurly.store import reports as reports_store
from demurly.store.db import Database


def shortfalls(
    db: Database,
    *,
    as_of: str,
    customer_code: str | None = None,
    min_amount_cents: int = 0,
    min_days: int = 0,
) -> dict[str, Any]:
    """The invoices where the money stopped short, biggest gap first.

    ``min_days`` counts from the last payment rather than from the due date: an
    invoice part-paid yesterday is a customer in the middle of paying, and one
    part-paid two months ago is a customer who has decided the rest is not owed.
    """
    if min_amount_cents < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, "min amount cannot be negative", field="min_amount"
        )
    if min_days < 0:
        raise DemurlyError(ErrorCode.INVALID_VALUE, "min days cannot be negative", field="min_days")
    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    conn = db.connection
    last_paid = receipts.last_payment_by_invoice(conn)
    promised: dict[int, int] = {}
    for promise in promises_store.list_promises(conn, open_only=True, customer_code=wanted):
        invoice_id = int(promise["invoice_id"])
        promised[invoice_id] = promised.get(invoice_id, 0) + int(promise["amount_cents"])
    rows: list[dict[str, Any]] = []
    for row in reports_store.overdue_invoices(conn, as_of=day.isoformat()):
        if wanted is not None and str(row["customer_code"]).upper() != wanted:
            continue
        gap = outstanding_cents(row)
        paid = int(row["paid_cents"])
        if gap <= 0 or paid <= 0:
            continue
        paid_on = last_paid.get(int(row["invoice_id"]))
        since = (
            None if paid_on is None else days_between(parse_date(paid_on, field="received_on"), day)
        )
        if gap < min_amount_cents:
            continue
        if since is not None and since < min_days:
            continue
        promised_cents = promised.get(int(row["invoice_id"]), 0)
        rows.append(
            {
                "number": row["number"],
                "customer": row["customer_code"],
                "issued_on": row["issued_on"],
                "due_on": row["due_on"],
                "total": format_cents(int(row["total_cents"])),
                "paid": format_cents(paid),
                "gap": format_cents(gap),
                "gap_cents": gap,
                "paid_pct": round(paid * 100 / int(row["total_cents"]), 1)
                if int(row["total_cents"])
                else 0.0,
                "days_late": int(row["days_late"]),
                "last_payment_on": paid_on,
                "days_since_payment": since,
                "promised": format_cents(promised_cents),
                "promised_cents": promised_cents,
                "uncovered": format_cents(max(0, gap - promised_cents)),
                "uncovered_cents": max(0, gap - promised_cents),
            }
        )
    rows.sort(key=lambda item: (-int(item["gap_cents"]), str(item["number"])))
    return {
        "as_of": format_date(day),
        "customer": wanted,
        "min_amount": format_cents(min_amount_cents),
        "min_days": min_days,
        "invoices": rows,
        "count": len(rows),
        "gap_cents": sum(int(row["gap_cents"]) for row in rows),
        "gap": format_cents(sum(int(row["gap_cents"]) for row in rows)),
        "uncovered_cents": sum(int(row["uncovered_cents"]) for row in rows),
        "uncovered": format_cents(sum(int(row["uncovered_cents"]) for row in rows)),
        "customers": sorted({str(row["customer"]) for row in rows}),
        "by_segment": _by_segment(db, rows),
    }


def _by_segment(db: Database, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The gaps rolled up by segment, because a trade settles its invoices its way.

    A segment that pays most of every invoice and stops is a different problem
    from one that never pays at all, and the totals look the same.
    """
    from demurly.domain.segments import roll_up, segment_map

    rolled = roll_up(
        rows,
        segments=segment_map(db),
        cents_keys=("gap_cents", "uncovered_cents", "promised_cents"),
    )
    rolled.sort(key=lambda row: -int(row["uncovered_cents"]))
    return rolled


__all__ = ["shortfalls"]
