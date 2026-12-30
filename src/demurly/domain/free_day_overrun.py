"""Periods granted more free days than the box sat for."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def free_day_overrun(db: Database) -> dict[str, Any]:
    """Closed periods whose free days are more than the days the clock ran.

    Free days are granted up to the day the box leaves, so a period that carries more
    of them than the wait itself is a tariff changed after the fact or a free-day
    grant written against the wrong clock. Either way the bill came out smaller than
    the desk meant, and the extra days are the size of it.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT p.id, p.charge_kind, p.start_on, p.end_on, p.elapsed_days, p.free_days,
               p.billable_days, p.amount_cents, p.status,
               c.number AS container_number, b.code AS booking_code,
               cu.code AS customer_code, ca.code AS carrier_code
        FROM charge_periods p
        JOIN containers c ON c.id = p.container_id
        JOIN bookings b ON b.id = p.booking_id
        JOIN customers cu ON cu.id = b.customer_id
        JOIN carriers ca ON ca.id = b.carrier_id
        WHERE p.status <> 'void' AND p.free_days > p.elapsed_days
        ORDER BY (p.free_days - p.elapsed_days) DESC, p.id
        """,
        {},
    )
    periods: list[dict[str, Any]] = []
    for row in rows:
        periods.append(
            {
                "period": int(row["id"]),
                "container": row["container_number"],
                "booking": row["booking_code"],
                "customer": row["customer_code"],
                "carrier": row["carrier_code"],
                "kind": row["charge_kind"],
                "start_on": row["start_on"],
                "end_on": row["end_on"],
                "elapsed_days": int(row["elapsed_days"]),
                "free_days": int(row["free_days"]),
                "extra_days": int(row["free_days"]) - int(row["elapsed_days"]),
                "billable_days": int(row["billable_days"]),
                "status": row["status"],
            }
        )
    by_carrier: dict[str, dict[str, Any]] = {}
    for entry in periods:
        bucket = by_carrier.setdefault(
            str(entry["carrier"]), {"carrier": str(entry["carrier"]), "periods": 0, "days": 0}
        )
        bucket["periods"] = int(bucket["periods"]) + 1
        bucket["days"] = int(bucket["days"]) + int(entry["extra_days"])
    carriers = [
        {"carrier": bucket["carrier"], "periods": bucket["periods"], "extra_days": bucket["days"]}
        for bucket in by_carrier.values()
    ]
    carriers.sort(key=lambda row: (-int(row["extra_days"]), str(row["carrier"])))
    return {
        "periods": periods,
        "count": len(periods),
        "extra_days": sum(int(entry["extra_days"]) for entry in periods),
        "by_carrier": carriers,
    }


__all__ = ["free_day_overrun"]
