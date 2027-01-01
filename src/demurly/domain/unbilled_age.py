"""Closed clocks still waiting for an invoice, by how long they have waited."""

from __future__ import annotations

from typing import Any

from demurly.domain.bands import band_for, roll_bands
from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.money import format_cents
from demurly.store import fragments
from demurly.store.db import Database
from demurly.store.query import fetch_all

BANDS = ((0, 30, "0-30"), (31, 60, "31-60"), (61, 90, "61-90"), (91, None, "90+"))


def unbilled_age(
    db: Database, *, as_of: str, min_amount_cents: int = 0, customer_code: str | None = None
) -> dict[str, Any]:
    """The unbilled periods by the age of the wait, in the receivable ageing bands.

    A clock that closed last week is work the desk has not got to yet; the same one
    closed a quarter ago is money that will be argued about when it finally goes
    out, so the report counts the wait rather than only the total.
    """
    day = parse_date(as_of, field="as_of")
    rows = fetch_all(
        db.connection,
        fragments.compose(
            fragments.PERIOD_AMOUNTS,
            """
        SELECT p.id, p.charge_kind, p.end_on, p.billable_cents AS amount_cents,
               c.number AS container_number, b.code AS booking_code,
               cu.code AS customer_code, ca.code AS carrier_code
        FROM period_amounts p
        JOIN containers c ON c.id = p.container_id
        JOIN bookings b ON b.id = p.booking_id
        JOIN customers cu ON cu.id = b.customer_id
        JOIN carriers ca ON ca.id = b.carrier_id
        WHERE p.status = 'closed'
        ORDER BY p.end_on, p.id
        """,
        ),
        {},
    )
    periods: list[dict[str, Any]] = []
    for row in rows:
        if customer_code and row["customer_code"] != customer_code.strip().upper():
            continue
        closed = parse_date(str(row["end_on"]), field="end_on")
        days = days_between(closed, day)
        if days < 0:
            continue
        amount = int(row["amount_cents"])
        if amount < min_amount_cents or amount <= 0:
            continue
        periods.append(
            {
                "period": int(row["id"]),
                "customer": row["customer_code"],
                "carrier": row["carrier_code"],
                "container": row["container_number"],
                "booking": row["booking_code"],
                "kind": row["charge_kind"],
                "end_on": row["end_on"],
                "days_waiting": days,
                "band": band_for(days, BANDS),
                "amount_cents": amount,
                "amount": format_cents(amount),
            }
        )
    periods.sort(key=lambda entry: (-int(entry["days_waiting"]), -int(entry["amount_cents"])))
    bands = roll_bands(periods, BANDS, count_key="periods")
    by_carrier: dict[str, dict[str, Any]] = {}
    for entry in periods:
        bucket = by_carrier.setdefault(
            str(entry["carrier"]),
            {"carrier": str(entry["carrier"]), "periods": 0, "oldest_days": 0, "cents": 0},
        )
        bucket["periods"] = int(bucket["periods"]) + 1
        bucket["oldest_days"] = max(int(bucket["oldest_days"]), int(entry["days_waiting"]))
        bucket["cents"] = int(bucket["cents"]) + int(entry["amount_cents"])
    carriers = [
        {
            "carrier": bucket["carrier"],
            "periods": bucket["periods"],
            "oldest_days": bucket["oldest_days"],
            "amount": format_cents(int(bucket["cents"])),
            "amount_cents": int(bucket["cents"]),
        }
        for bucket in by_carrier.values()
    ]
    carriers.sort(key=lambda row: (-int(row["oldest_days"]), -int(row["amount_cents"])))
    by_customer: dict[str, dict[str, Any]] = {}
    for entry in periods:
        bucket = by_customer.setdefault(
            str(entry["customer"]),
            {"customer": str(entry["customer"]), "periods": 0, "oldest_days": 0, "cents": 0},
        )
        bucket["periods"] = int(bucket["periods"]) + 1
        bucket["oldest_days"] = max(int(bucket["oldest_days"]), int(entry["days_waiting"]))
        bucket["cents"] = int(bucket["cents"]) + int(entry["amount_cents"])
    customers = [
        {
            "customer": bucket["customer"],
            "periods": bucket["periods"],
            "oldest_days": bucket["oldest_days"],
            "amount": format_cents(int(bucket["cents"])),
            "amount_cents": int(bucket["cents"]),
        }
        for bucket in by_customer.values()
    ]
    customers.sort(key=lambda row: (-int(row["oldest_days"]), -int(row["amount_cents"])))
    total = sum(int(entry["amount_cents"]) for entry in periods)
    return {
        "as_of": format_date(day),
        "min_amount": format_cents(min_amount_cents),
        "periods": periods,
        "count": len(periods),
        "amount_cents": total,
        "amount": format_cents(total),
        "oldest_days": max((int(entry["days_waiting"]) for entry in periods), default=0),
        "bands": bands,
        "by_customer": customers,
        "by_carrier": carriers,
    }


__all__ = ["unbilled_age"]
