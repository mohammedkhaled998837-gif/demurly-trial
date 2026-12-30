"""Cycles that sat far longer than the book's usual turn."""

from __future__ import annotations

from statistics import median
from typing import Any

from demurly.domain.dates import days_between, parse_date
from demurly.store.db import Database
from demurly.store.query import fetch_all


def turn_outliers(db: Database, *, factor: float = 2.0) -> dict[str, Any]:
    """The closed cycles whose turn is more than twice the book's median.

    A median turn is what the desk plans a week around, so a cycle far above it is
    either a customer who could not take the box or a clock nobody closed. Both are
    worth a phone call, and the median is the only yardstick that does not need a
    tariff to exist before the desk can see the odd one out.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT b.code AS booking_code, cu.code AS customer_code, ca.code AS carrier_code,
               c.number AS container_number,
               (SELECT MIN(m.occurred_on) FROM moves m
                WHERE m.container_id = c.id AND m.booking_id = b.id
                  AND m.kind = 'discharge') AS discharged_on,
               (SELECT MIN(m.occurred_on) FROM moves m
                WHERE m.container_id = c.id AND m.booking_id = b.id
                  AND m.kind = 'empty_return') AS returned_on
        FROM bookings b
        JOIN customers cu ON cu.id = b.customer_id
        JOIN carriers ca ON ca.id = b.carrier_id
        JOIN containers c ON c.carrier_id = b.carrier_id
        ORDER BY b.code, c.number
        """,
        {},
    )
    cycles: list[dict[str, Any]] = []
    for row in rows:
        discharged = row["discharged_on"]
        returned = row["returned_on"]
        if discharged is None or returned is None:
            continue
        days = days_between(
            parse_date(str(discharged), field="discharged_on"),
            parse_date(str(returned), field="returned_on"),
        )
        cycles.append(
            {
                "booking": row["booking_code"],
                "container": row["container_number"],
                "customer": row["customer_code"],
                "carrier": row["carrier_code"],
                "discharged_on": discharged,
                "returned_on": returned,
                "days": days,
            }
        )
    if not cycles:
        return {
            "factor": factor,
            "median_days": 0.0,
            "cycles": [],
            "count": 0,
            "bookings": 0,
            "by_customer": [],
        }
    typical = float(median(int(cycle["days"]) for cycle in cycles))
    outliers = [cycle for cycle in cycles if float(cycle["days"]) > typical * factor]
    for cycle in outliers:
        cycle["over_median_days"] = int(cycle["days"]) - int(typical)
        cycle["times_median"] = round(float(cycle["days"]) / typical, 1) if typical else 0.0
        cycle["days_text"] = f"{cycle['days']} days"
    outliers.sort(key=lambda cycle: (-int(cycle["days"]), str(cycle["booking"])))
    by_customer: dict[str, dict[str, Any]] = {}
    for cycle in outliers:
        bucket = by_customer.setdefault(
            str(cycle["customer"]), {"customer": str(cycle["customer"]), "cycles": 0, "days": 0}
        )
        bucket["cycles"] = int(bucket["cycles"]) + 1
        bucket["days"] = int(bucket["days"]) + int(cycle["days"])
    customers = [
        {
            "customer": bucket["customer"],
            "cycles": bucket["cycles"],
            "days": bucket["days"],
        }
        for bucket in by_customer.values()
    ]
    customers.sort(key=lambda row: (-int(row["days"]), str(row["customer"])))
    return {
        "factor": factor,
        "median_days": typical,
        "cycles": outliers,
        "count": len(outliers),
        "bookings": len({cycle["booking"] for cycle in outliers}),
        "by_customer": customers,
    }


__all__ = ["turn_outliers"]
