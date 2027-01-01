"""Open disputes by how long they have been waiting for an answer."""

from __future__ import annotations

from typing import Any

from demurly.domain.bands import band_for, roll_bands
from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.money import format_cents
from demurly.specs.enums import DisputeStatus
from demurly.store import disputes as disputes_store
from demurly.store.db import Database

BANDS = ((0, 7, "0-7"), (8, 30, "8-30"), (31, 60, "31-60"), (61, None, "60+"))


def open_dispute_ageing(
    db: Database, *, as_of: str, customer_code: str | None = None
) -> dict[str, Any]:
    """The open arguments by the days they have stood, with the money at stake.

    A dispute open for a week is a question somebody is answering; the same one open
    for two months is money the desk cannot bill and a customer who has stopped
    asking. The bands match the receivable ageing so the two read side by side.
    """
    day = parse_date(as_of, field="as_of")
    rows = disputes_store.list_disputes(db.connection, status=DisputeStatus.OPEN)
    open_rows: list[dict[str, Any]] = []
    for row in rows:
        if customer_code and row["customer_code"] != customer_code.strip().upper():
            continue
        opened = parse_date(str(row["opened_on"]), field="opened_on")
        days = days_between(opened, day)
        if days < 0:
            continue
        open_rows.append(
            {
                "dispute": int(row["id"]),
                "customer": row["customer_code"],
                "container": row["container_number"],
                "carrier": row["carrier_code"],
                "kind": row["charge_kind"],
                "opened_on": row["opened_on"],
                "days_open": days,
                "band": band_for(days, BANDS),
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
            }
        )
    open_rows.sort(key=lambda entry: (-int(entry["days_open"]), -int(entry["amount_cents"])))
    bands = roll_bands(open_rows, BANDS, count_key="disputes")
    by_month: dict[str, dict[str, Any]] = {}
    for entry in open_rows:
        month = str(entry["opened_on"])[:7]
        bucket = by_month.setdefault(
            month, {"month": month, "disputes": 0, "cents": 0, "oldest_days": 0}
        )
        bucket["disputes"] = int(bucket["disputes"]) + 1
        bucket["cents"] = int(bucket["cents"]) + int(entry["amount_cents"])
        bucket["oldest_days"] = max(int(bucket["oldest_days"]), int(entry["days_open"]))
    months = [
        {
            "month": bucket["month"],
            "disputes": bucket["disputes"],
            "oldest_days": bucket["oldest_days"],
            "amount": format_cents(int(bucket["cents"])),
            "amount_cents": int(bucket["cents"]),
        }
        for bucket in sorted(by_month.values(), key=lambda item: str(item["month"]))
    ]
    by_customer: dict[str, dict[str, Any]] = {}
    for entry in open_rows:
        bucket = by_customer.setdefault(
            str(entry["customer"]),
            {"customer": str(entry["customer"]), "disputes": 0, "oldest_days": 0, "cents": 0},
        )
        bucket["disputes"] = int(bucket["disputes"]) + 1
        bucket["oldest_days"] = max(int(bucket["oldest_days"]), int(entry["days_open"]))
        bucket["cents"] = int(bucket["cents"]) + int(entry["amount_cents"])
    customers = [
        {
            "customer": bucket["customer"],
            "disputes": bucket["disputes"],
            "oldest_days": bucket["oldest_days"],
            "amount": format_cents(int(bucket["cents"])),
            "amount_cents": int(bucket["cents"]),
        }
        for bucket in by_customer.values()
    ]
    customers.sort(key=lambda row: (-int(row["oldest_days"]), -int(row["amount_cents"])))
    total = sum(int(entry["amount_cents"]) for entry in open_rows)
    return {
        "as_of": format_date(day),
        "disputes": open_rows,
        "count": len(open_rows),
        "amount_cents": total,
        "amount": format_cents(total),
        "oldest_days": max((int(entry["days_open"]) for entry in open_rows), default=0),
        "bands": bands,
        "by_customer": customers,
        "by_month": months,
    }


__all__ = ["open_dispute_ageing"]
