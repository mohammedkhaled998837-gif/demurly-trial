"""Disputes opened after the claim window the account was given."""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, parse_date
from demurly.domain.money import format_cents
from demurly.domain.rollups import by_month
from demurly.store.db import Database
from demurly.store.query import fetch_all


def late_claims(db: Database) -> dict[str, Any]:
    """Every dispute opened after the claim window had closed.

    The window is the desk's promise that a customer has that many days to argue
    about a bill. A dispute inside it is the promise working; the same dispute after
    it is the desk deciding, again, whether to honour a promise it wrote down, and
    the days past the window are the size of that decision.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT d.id, d.opened_on, d.status, d.reason, d.decided_on,
               p.end_on, p.amount_cents, p.charge_kind,
               c.number AS container_number, cu.code AS customer_code,
               cu.claim_window_days AS window_days
        FROM disputes d
        JOIN charge_periods p ON p.id = d.period_id
        JOIN containers c ON c.id = p.container_id
        JOIN bookings b ON b.id = p.booking_id
        JOIN customers cu ON cu.id = b.customer_id
        WHERE cu.claim_window_days > 0
        ORDER BY d.opened_on DESC, d.id DESC
        """,
        {},
    )
    late: list[dict[str, Any]] = []
    for row in rows:
        window = int(row["window_days"])
        opened = parse_date(str(row["opened_on"]), field="opened_on")
        closed = parse_date(str(row["end_on"]), field="end_on")
        days = days_between(closed, opened)
        if days <= window:
            continue
        late.append(
            {
                "dispute": int(row["id"]),
                "customer": row["customer_code"],
                "container": row["container_number"],
                "kind": row["charge_kind"],
                "period_end": row["end_on"],
                "opened_on": row["opened_on"],
                "window_days": window,
                "days_after_close": days,
                "days_past_window": days - window,
                "status": row["status"],
                "reason": str(row["reason"]).strip() or "no reason recorded",
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
            }
        )
    late.sort(key=lambda entry: (-int(entry["days_past_window"]), -int(entry["amount_cents"])))
    months = by_month(
        late,
        date_key="opened_on",
        count_key="claims",
    )
    by_customer: dict[str, dict[str, Any]] = {}
    for entry in late:
        bucket = by_customer.setdefault(
            str(entry["customer"]), {"customer": str(entry["customer"]), "disputes": 0, "cents": 0}
        )
        bucket["disputes"] = int(bucket["disputes"]) + 1
        bucket["cents"] = int(bucket["cents"]) + int(entry["amount_cents"])
    customers = [
        {
            "customer": bucket["customer"],
            "disputes": bucket["disputes"],
            "amount": format_cents(int(bucket["cents"])),
            "amount_cents": int(bucket["cents"]),
        }
        for bucket in by_customer.values()
    ]
    customers.sort(key=lambda row: -int(row["amount_cents"]))
    total = sum(int(entry["amount_cents"]) for entry in late)
    return {
        "claims": late,
        "count": len(late),
        "amount_cents": total,
        "amount": format_cents(total),
        "worst_days": max((int(entry["days_past_window"]) for entry in late), default=0),
        "by_customer": customers,
        "by_month": months,
    }


__all__ = ["late_claims"]
