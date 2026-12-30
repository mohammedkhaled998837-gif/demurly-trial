"""Standing promises with no call booked against them."""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, parse_date
from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def uncovered_promises(db: Database, *, as_of: str, days: int = 7) -> dict[str, Any]:
    """Promises falling due inside the window with no next chase booked.

    A promise is only as good as the call before its date. The desk can see the date on
    the file and still let it pass, so the report lists the ones coming due with nothing
    in the diary, and the days left are the time there is to book the call.
    """
    day = parse_date(as_of, field="as_of")
    rows = fetch_all(
        db.connection,
        """
        SELECT p.id, p.promised_on, p.amount_cents, v.number AS invoice_number,
               cu.code AS customer_code,
               (SELECT c.chased_on FROM promise_chases c WHERE c.promise_id = p.id
                ORDER BY c.chased_on DESC, c.id DESC LIMIT 1) AS last_chased_on,
               (SELECT c.next_on FROM promise_chases c WHERE c.promise_id = p.id
                AND c.next_on IS NOT NULL ORDER BY c.chased_on DESC, c.id DESC LIMIT 1)
                   AS next_on
        FROM payment_promises p
        JOIN invoices v ON v.id = p.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE p.kept_on IS NULL AND p.broken_on IS NULL AND v.status <> 'void'
        ORDER BY p.promised_on, p.id
        """,
        {},
    )
    uncovered: list[dict[str, Any]] = []
    for row in rows:
        promised = parse_date(str(row["promised_on"]), field="promised_on")
        left = days_between(day, promised)
        if left > days:
            continue
        next_on = row["next_on"]
        if next_on is not None and str(next_on) >= str(row["promised_on"]):
            continue
        uncovered.append(
            {
                "promise": int(row["id"]),
                "invoice": row["invoice_number"],
                "customer": row["customer_code"],
                "promised_on": row["promised_on"],
                "days_left": left,
                "last_chased_on": row["last_chased_on"],
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
                "never_chased": row["last_chased_on"] is None,
            }
        )
    uncovered.sort(key=lambda entry: (int(entry["days_left"]), -int(entry["amount_cents"])))
    by_customer: dict[str, dict[str, Any]] = {}
    for entry in uncovered:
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
    total = sum(int(entry["amount_cents"]) for entry in uncovered)
    return {
        "as_of": day.isoformat(),
        "within_days": days,
        "promises": uncovered,
        "count": len(uncovered),
        "amount_cents": total,
        "amount": format_cents(total),
        "never_chased": sum(1 for entry in uncovered if entry["never_chased"]),
        "by_customer": customers,
    }


__all__ = ["uncovered_promises"]
