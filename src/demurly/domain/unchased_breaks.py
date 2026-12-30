"""Promises that broke without a single chase on them."""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, parse_date
from demurly.domain.money import format_cents
from demurly.domain.rollups import by_month
from demurly.store.db import Database
from demurly.store.query import fetch_all


def unchased_breaks(db: Database, *, as_of: str) -> dict[str, Any]:
    """Broken promises the desk never chased, with the days it waited.

    A promise that broke after three calls is a customer who could not pay; the same
    promise that broke after none is a desk that wrote the date down and waited for
    it. The report counts the silence, because the second kind is the one that can
    be fixed without the customer changing anything.
    """
    day = parse_date(as_of, field="as_of")
    rows = fetch_all(
        db.connection,
        """
        SELECT p.id, p.promised_on, p.broken_on, p.amount_cents,
               v.number AS invoice_number, cu.code AS customer_code,
               (SELECT count(*) FROM promise_chases c WHERE c.promise_id = p.id) AS chases
        FROM payment_promises p
        JOIN invoices v ON v.id = p.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE p.broken_on IS NOT NULL AND v.status <> 'void'
        ORDER BY p.broken_on DESC, p.id DESC
        """,
        {},
    )
    breaks: list[dict[str, Any]] = []
    for row in rows:
        if int(row["chases"]) > 0:
            continue
        broken = parse_date(str(row["broken_on"]), field="broken_on")
        breaks.append(
            {
                "promise": int(row["id"]),
                "invoice": row["invoice_number"],
                "customer": row["customer_code"],
                "promised_on": row["promised_on"],
                "broken_on": row["broken_on"],
                "days_late": days_between(
                    parse_date(str(row["promised_on"]), field="promised_on"), broken
                ),
                "waited_days": days_between(broken, day),
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
            }
        )
    breaks.sort(key=lambda entry: (-int(entry["waited_days"]), -int(entry["amount_cents"])))
    months = by_month(
        breaks,
        date_key="broken_on",
        count_key="promises",
    )
    by_customer: dict[str, dict[str, Any]] = {}
    for entry in breaks:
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
    customers.sort(key=lambda row: (-int(row["promises"]), -int(row["amount_cents"])))
    total = sum(int(entry["amount_cents"]) for entry in breaks)
    return {
        "as_of": day.isoformat(),
        "breaks": breaks,
        "count": len(breaks),
        "amount_cents": total,
        "amount": format_cents(total),
        "by_customer": customers,
        "by_month": months,
    }


__all__ = ["unchased_breaks"]
