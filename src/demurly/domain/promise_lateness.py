"""Promises that were kept, and the days they were kept late."""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, parse_date
from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all

BANDS = ((0, 0, "on the day"), (1, 7, "1-7 days"), (8, 30, "8-30 days"), (31, None, "30+ days"))


def _band(days: int) -> str:
    for low, high, label in BANDS:
        if days >= low and (high is None or days <= high):
            return label
    return BANDS[-1][2]


def promise_lateness(db: Database) -> dict[str, Any]:
    """Promises the customer did keep, counted by how late the money arrived.

    A kept promise reads as a kept promise in a share, and a customer who pays a
    fortnight after every date he gives is not the same customer as one who pays on
    the day. The bands say which, and the share says how much of the kept money came
    in late.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT p.id, p.promised_on, p.kept_on, p.amount_cents,
               v.number AS invoice_number, cu.code AS customer_code
        FROM payment_promises p
        JOIN invoices v ON v.id = p.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE p.kept_on IS NOT NULL AND v.status <> 'void'
        ORDER BY p.kept_on DESC, p.id DESC
        """,
        {},
    )
    kept: list[dict[str, Any]] = []
    for row in rows:
        late = days_between(
            parse_date(str(row["promised_on"]), field="promised_on"),
            parse_date(str(row["kept_on"]), field="kept_on"),
        )
        kept.append(
            {
                "promise": int(row["id"]),
                "invoice": row["invoice_number"],
                "customer": row["customer_code"],
                "promised_on": row["promised_on"],
                "kept_on": row["kept_on"],
                "days_late": late,
                "band": _band(late),
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
            }
        )
    buckets: dict[str, dict[str, Any]] = {
        label: {"band": label, "promises": 0, "cents": 0} for _low, _high, label in BANDS
    }
    for entry in kept:
        bucket = buckets[str(entry["band"])]
        bucket["promises"] = int(bucket["promises"]) + 1
        bucket["cents"] = int(bucket["cents"]) + int(entry["amount_cents"])
    bands = [
        {
            "band": bucket["band"],
            "promises": bucket["promises"],
            "amount": format_cents(int(bucket["cents"])),
            "amount_cents": int(bucket["cents"]),
        }
        for bucket in buckets.values()
    ]
    by_month: dict[str, dict[str, Any]] = {}
    for entry in kept:
        month = str(entry["kept_on"])[:7]
        bucket = by_month.setdefault(month, {"month": month, "kept": 0, "late": 0, "days": 0})
        bucket["kept"] = int(bucket["kept"]) + 1
        bucket["days"] = int(bucket["days"]) + int(entry["days_late"])
        if int(entry["days_late"]) > 0:
            bucket["late"] = int(bucket["late"]) + 1
    months = [
        {
            "month": bucket["month"],
            "kept": bucket["kept"],
            "late": bucket["late"],
            "late_share": round(100.0 * int(bucket["late"]) / int(bucket["kept"]), 1)
            if int(bucket["kept"])
            else 0.0,
            "average_late_days": round(int(bucket["days"]) / int(bucket["kept"]), 1)
            if int(bucket["kept"])
            else 0.0,
        }
        for bucket in sorted(by_month.values(), key=lambda item: str(item["month"]))
    ]
    by_customer: dict[str, dict[str, Any]] = {}
    for entry in kept:
        bucket = by_customer.setdefault(
            str(entry["customer"]),
            {"customer": str(entry["customer"]), "kept": 0, "days": 0, "worst_days": 0},
        )
        bucket["kept"] = int(bucket["kept"]) + 1
        bucket["days"] = int(bucket["days"]) + int(entry["days_late"])
        bucket["worst_days"] = max(int(bucket["worst_days"]), int(entry["days_late"]))
    customers = [
        {
            "customer": bucket["customer"],
            "kept": bucket["kept"],
            "average_late_days": round(int(bucket["days"]) / int(bucket["kept"]), 1)
            if int(bucket["kept"])
            else 0.0,
            "worst_days": bucket["worst_days"],
        }
        for bucket in by_customer.values()
    ]
    customers.sort(key=lambda row: (-float(row["average_late_days"]), str(row["customer"])))
    late_rows = [entry for entry in kept if int(entry["days_late"]) > 0]
    total = sum(int(entry["amount_cents"]) for entry in kept)
    late_total = sum(int(entry["amount_cents"]) for entry in late_rows)
    return {
        "promises": kept,
        "count": len(kept),
        "late": len(late_rows),
        "late_share": round(100.0 * late_total / total, 1) if total else 0.0,
        "average_late_days": round(sum(int(entry["days_late"]) for entry in kept) / len(kept), 1)
        if kept
        else 0.0,
        "bands": bands,
        "by_customer": customers,
        "by_month": months,
    }


__all__ = ["promise_lateness"]
