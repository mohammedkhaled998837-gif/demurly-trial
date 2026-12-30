"""Clocks that ran past their free days and were billed nothing."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def zero_billed(db: Database) -> dict[str, Any]:
    """Closed periods with billable days and no money on them.

    A period only comes out at nothing when its billable days are none, so a period
    that carries billable days and still adds up to zero is a tariff with a missing
    tier or a rate keyed as nothing. The clock ran, the free days passed, and the
    bill says the wait was free.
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
        WHERE p.status <> 'void' AND p.billable_days > 0 AND p.amount_cents = 0
        ORDER BY p.billable_days DESC, p.id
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
                "billable_days": int(row["billable_days"]),
                "status": row["status"],
                "amount": format_cents(int(row["amount_cents"])),
            }
        )
    by_carrier: dict[str, dict[str, Any]] = {}
    for entry in periods:
        bucket = by_carrier.setdefault(
            str(entry["carrier"]), {"carrier": str(entry["carrier"]), "periods": 0, "days": 0}
        )
        bucket["periods"] = int(bucket["periods"]) + 1
        bucket["days"] = int(bucket["days"]) + int(entry["billable_days"])
    carriers = [
        {"carrier": bucket["carrier"], "periods": bucket["periods"], "days": bucket["days"]}
        for bucket in by_carrier.values()
    ]
    carriers.sort(key=lambda row: (-int(row["days"]), str(row["carrier"])))
    return {
        "periods": periods,
        "count": len(periods),
        "days": sum(int(entry["billable_days"]) for entry in periods),
        "by_carrier": carriers,
    }


__all__ = ["zero_billed"]
