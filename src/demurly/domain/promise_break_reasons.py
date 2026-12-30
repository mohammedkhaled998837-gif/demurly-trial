"""Why promises broke: the excuse that keeps coming back."""

from __future__ import annotations

import json
from typing import Any

from demurly.domain.money import format_cents
from demurly.domain.rollups import by_month
from demurly.store.db import Database
from demurly.store.query import fetch_all


def promise_break_reasons(db: Database) -> dict[str, Any]:
    """Broken promises grouped by the reason the customer gave.

    Each break on its own is a customer with a bad week; the same sentence twenty
    times is the desk accepting a story it should not, and the report puts the
    money behind each sentence so the argument is about the largest one.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT a.id, a.actor, a.detail_json,
               p.amount_cents, p.broken_on, v.number AS invoice_number,
               cu.code AS customer_code
        FROM audit_log a
        JOIN payment_promises p ON p.id = CAST(json_extract(a.detail_json, '$.promise') AS INTEGER)
        JOIN invoices v ON v.id = p.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE a.action = 'promise.broken'
        ORDER BY a.id
        """,
        {},
    )
    breaks: list[dict[str, Any]] = []
    for row in rows:
        detail = json.loads(str(row["detail_json"]))
        reason = str(detail.get("reason", "")).strip() or "no reason recorded"
        breaks.append(
            {
                "promise": int(detail.get("promise", 0)),
                "invoice": row["invoice_number"],
                "customer": row["customer_code"],
                "broken_on": row["broken_on"],
                "reason": reason,
                "taken_by": row["actor"],
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
            }
        )
    grouped: dict[str, dict[str, Any]] = {}
    for entry in breaks:
        key = str(entry["reason"]).strip().lower()
        bucket = grouped.setdefault(
            key,
            {"reason": entry["reason"], "promises": 0, "cents": 0, "customers": set()},
        )
        bucket["promises"] = int(bucket["promises"]) + 1
        bucket["cents"] = int(bucket["cents"]) + int(entry["amount_cents"])
        bucket["customers"].add(str(entry["customer"]))
    reasons = [
        {
            "reason": bucket["reason"],
            "promises": bucket["promises"],
            "customers": len(bucket["customers"]),
            "amount": format_cents(int(bucket["cents"])),
            "amount_cents": int(bucket["cents"]),
        }
        for bucket in grouped.values()
    ]
    reasons.sort(key=lambda row: (-int(row["promises"]), -int(row["amount_cents"])))
    months = by_month(
        breaks,
        date_key="broken_on",
        count_key="promises",
    )
    by_customer: dict[str, dict[str, Any]] = {}
    for entry in breaks:
        bucket = by_customer.setdefault(
            str(entry["customer"]), {"customer": str(entry["customer"]), "broken": 0, "cents": 0}
        )
        bucket["broken"] = int(bucket["broken"]) + 1
        bucket["cents"] = int(bucket["cents"]) + int(entry["amount_cents"])
    customers = [
        {
            "customer": bucket["customer"],
            "broken": bucket["broken"],
            "amount": format_cents(int(bucket["cents"])),
            "amount_cents": int(bucket["cents"]),
        }
        for bucket in by_customer.values()
    ]
    customers.sort(key=lambda row: (-int(row["broken"]), -int(row["amount_cents"])))
    total = sum(int(entry["amount_cents"]) for entry in breaks)
    return {
        "breaks": breaks,
        "count": len(breaks),
        "amount_cents": total,
        "amount": format_cents(total),
        "reasons": reasons,
        "by_customer": customers,
        "by_month": months,
    }


__all__ = ["promise_break_reasons"]
