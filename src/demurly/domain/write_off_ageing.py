"""Write-offs by how old the bill was when the desk gave up on it."""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, parse_date
from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all

BANDS = ((0, 90, "0-90"), (91, 180, "91-180"), (181, 365, "181-365"), (366, None, "365+"))


def _band(days: int) -> str:
    for low, high, label in BANDS:
        if days >= low and (high is None or days <= high):
            return label
    return BANDS[-1][2]


def write_off_ageing(db: Database) -> dict[str, Any]:
    """The money given up, by the age of the bill on the day it was given up.

    A write-off at ninety days is a policy the desk chose; the same write-off at
    thirty is a desk that gave up early, and the two look identical in a total. The
    reversed ones are left out because a reversed write-off was never given up.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT w.id, w.written_on, w.amount_cents, w.reason, w.created_by,
               v.number AS invoice_number, v.issued_on, cu.code AS customer_code
        FROM write_offs w
        JOIN invoices v ON v.id = w.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE w.reversed_on IS NULL AND v.status <> 'void'
        ORDER BY w.written_on, w.id
        """,
        {},
    )
    entries: list[dict[str, Any]] = []
    for row in rows:
        issued = parse_date(str(row["issued_on"]), field="issued_on")
        written = parse_date(str(row["written_on"]), field="written_on")
        days = days_between(issued, written)
        entries.append(
            {
                "write_off": int(row["id"]),
                "invoice": row["invoice_number"],
                "customer": row["customer_code"],
                "issued_on": row["issued_on"],
                "written_on": row["written_on"],
                "days_old": days,
                "band": _band(days),
                "reason": str(row["reason"]).strip() or "no reason recorded",
                "written_by": row["created_by"],
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
            }
        )
    entries.sort(key=lambda entry: (-int(entry["amount_cents"]), -int(entry["days_old"])))
    buckets: dict[str, dict[str, Any]] = {
        label: {"band": label, "write_offs": 0, "amount_cents": 0} for _low, _high, label in BANDS
    }
    for entry in entries:
        bucket = buckets[str(entry["band"])]
        bucket["write_offs"] = int(bucket["write_offs"]) + 1
        bucket["amount_cents"] = int(bucket["amount_cents"]) + int(entry["amount_cents"])
    by_month: dict[str, dict[str, Any]] = {}
    for entry in entries:
        month = str(entry["written_on"])[:7]
        bucket = by_month.setdefault(
            month, {"month": month, "write_offs": 0, "cents": 0, "days": 0}
        )
        bucket["write_offs"] = int(bucket["write_offs"]) + 1
        bucket["cents"] = int(bucket["cents"]) + int(entry["amount_cents"])
        bucket["days"] = int(bucket["days"]) + int(entry["days_old"])
    months = [
        {
            "month": bucket["month"],
            "write_offs": bucket["write_offs"],
            "average_days": round(int(bucket["days"]) / int(bucket["write_offs"]), 1)
            if int(bucket["write_offs"])
            else 0.0,
            "amount": format_cents(int(bucket["cents"])),
            "amount_cents": int(bucket["cents"]),
        }
        for bucket in sorted(by_month.values(), key=lambda item: str(item["month"]))
    ]
    bands = [
        {
            "band": bucket["band"],
            "write_offs": bucket["write_offs"],
            "amount_cents": int(bucket["amount_cents"]),
            "amount": format_cents(int(bucket["amount_cents"])),
        }
        for bucket in buckets.values()
    ]
    total = sum(int(entry["amount_cents"]) for entry in entries)
    early = sum(int(entry["amount_cents"]) for entry in entries if int(entry["days_old"]) <= 90)
    return {
        "write_offs": entries,
        "count": len(entries),
        "amount_cents": total,
        "amount": format_cents(total),
        "average_days": round(sum(int(entry["days_old"]) for entry in entries) / len(entries), 1)
        if entries
        else 0.0,
        "early_cents": early,
        "early": format_cents(early),
        "early_share": round(100.0 * early / total, 1) if total else 0.0,
        "bands": bands,
        "by_month": months,
    }


__all__ = ["write_off_ageing"]
