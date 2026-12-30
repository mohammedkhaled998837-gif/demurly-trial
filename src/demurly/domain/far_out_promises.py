"""Promises taken for a date far past the bill they sit on."""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def far_out_promises(db: Database, *, as_of: str, days: int = 90) -> dict[str, Any]:
    """Standing promises dated further out than the desk's own patience.

    A promise for next week is a plan; one for next quarter is the desk agreeing to
    carry the money without saying so. The report names the date, the bill and the days
    between, because the limit the desk set on itself is the yardstick a customer
    cannot argue with.
    """
    day = parse_date(as_of, field="as_of")
    rows = fetch_all(
        db.connection,
        """
        SELECT p.id, p.promised_on, p.amount_cents, p.created_by,
               v.number AS invoice_number, v.issued_on, cu.code AS customer_code
        FROM payment_promises p
        JOIN invoices v ON v.id = p.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE p.kept_on IS NULL AND p.broken_on IS NULL AND v.status <> 'void'
        ORDER BY p.promised_on DESC, p.id DESC
        """,
        {},
    )
    far: list[dict[str, Any]] = []
    for row in rows:
        promised = parse_date(str(row["promised_on"]), field="promised_on")
        ahead = days_between(day, promised)
        if ahead <= days:
            continue
        far.append(
            {
                "promise": int(row["id"]),
                "invoice": row["invoice_number"],
                "customer": row["customer_code"],
                "issued_on": row["issued_on"],
                "promised_on": row["promised_on"],
                "days_ahead": ahead,
                "taken_by": row["created_by"],
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
            }
        )
    far.sort(key=lambda entry: (-int(entry["days_ahead"]), -int(entry["amount_cents"])))
    by_customer: dict[str, dict[str, Any]] = {}
    for entry in far:
        bucket = by_customer.setdefault(
            str(entry["customer"]), {"customer": str(entry["customer"]), "promises": 0, "cents": 0}
        )
        bucket["promises"] = int(bucket["promises"]) + 1
        bucket["cents"] = int(bucket["cents"]) + int(entry["amount_cents"])
    customers = [
        {
            "customer": bucket["customer"],
            "promises": bucket["promises"],
            "amount": format_cents(int(bucket["cents"])),
            "amount_cents": int(bucket["cents"]),
        }
        for bucket in by_customer.values()
    ]
    customers.sort(key=lambda row: -int(row["amount_cents"]))
    total = sum(int(entry["amount_cents"]) for entry in far)
    return {
        "as_of": format_date(day),
        "beyond_days": days,
        "promises": far,
        "count": len(far),
        "amount_cents": total,
        "amount": format_cents(total),
        "furthest_days": max((int(entry["days_ahead"]) for entry in far), default=0),
        "by_customer": customers,
    }


__all__ = ["far_out_promises"]
