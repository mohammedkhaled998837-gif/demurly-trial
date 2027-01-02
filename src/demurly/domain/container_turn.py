"""How long the boxes stay, and how often the desk earns nothing for the wait.

Free days are the part of the trade the desk has already agreed to give away, so
the question that decides next year's tariff is not how much demurrage was billed
but how close the customers run to the free time. A customer who returns every box
on day four against five free days never pays and never will; one who returns on
day nine is the account the desk is actually pricing. This report measures the
turn: from discharge to empty return, against the free time it had, per account
and per carrier.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, parse_date
from demurly.store.db import Database
from demurly.store.query import fetch_all


def container_turn(
    db: Database,
    *,
    customer_code: str | None = None,
    since: str | None = None,
) -> dict[str, Any]:
    """Turn days per booking, with the free time it had and whether it was charged.

    A booking still holding a box has no turn yet and is reported as open rather
    than as a fast one, also when its other boxes are back: the average is only over
    the cycles that finished, and the open ones are counted next to it so the reader
    can see how much of the book is still out. A booking whose boxes have not
    arrived is waiting, which is neither.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT b.code AS booking_code, cu.code AS customer_code, ca.code AS carrier_code,
               (SELECT MIN(m.occurred_on) FROM moves m
                 WHERE m.booking_id = b.id AND m.kind = 'discharge') AS discharged_on,
               (SELECT MAX(m.occurred_on) FROM moves m
                 WHERE m.booking_id = b.id AND m.kind = 'empty_return') AS returned_on,
               (SELECT count(*) FROM moves d
                 WHERE d.booking_id = b.id AND d.kind = 'discharge'
                   AND NOT EXISTS (SELECT 1 FROM moves r
                     WHERE r.booking_id = d.booking_id AND r.container_id = d.container_id
                       AND r.kind = 'empty_return' AND r.occurred_on >= d.occurred_on)
               ) AS still_out,
               (SELECT MIN(p.free_days) FROM charge_periods p
                 WHERE p.booking_id = b.id AND p.status <> 'void') AS free_days,
               (SELECT COALESCE(SUM(p.amount_cents), 0) FROM charge_periods p
                 WHERE p.booking_id = b.id AND p.status <> 'void') AS billed_cents
        FROM bookings b
        JOIN customers cu ON cu.id = b.customer_id
        JOIN carriers ca ON ca.id = b.carrier_id
        WHERE (:since IS NULL OR b.opened_on >= :since)
        ORDER BY b.opened_on, b.id
        """,
        {"since": since},
    )
    wanted = None if customer_code is None else customer_code.strip().upper()
    cycles: list[dict[str, Any]] = []
    for row in rows:
        code = str(row["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        discharged = row["discharged_on"]
        returned = row["returned_on"]
        free = row["free_days"]
        days = None
        still_out = int(row["still_out"])
        if discharged is not None and returned is not None and not still_out:
            days = days_between(
                parse_date(str(discharged), field="discharged_on"),
                parse_date(str(returned), field="returned_on"),
            )
        cycles.append(
            {
                "booking": row["booking_code"],
                "customer": code,
                "carrier": row["carrier_code"],
                "discharged_on": discharged,
                "returned_on": returned,
                "days": days,
                "free_days": None if free is None else int(free),
                "days_over_free": None
                if days is None or free is None
                else max(0, int(days) - int(free)),
                "billed_cents": int(row["billed_cents"]),
                "open": still_out > 0,
                "waiting": discharged is None,
                "charged": int(row["billed_cents"]) > 0,
            }
        )
    segments_by_code = {
        str(row["code"]): str(row["segment"] or "unassigned")
        for row in fetch_all(db.connection, "SELECT code, segment FROM customers", {})
    }
    for cycle in cycles:
        cycle["segment"] = segments_by_code.get(str(cycle["customer"]), "unassigned")
    closed = [cycle for cycle in cycles if cycle["days"] is not None]
    by_customer = _roll(cycles, "customer")
    by_carrier = _roll(cycles, "carrier")
    by_month = _by_month(cycles)
    by_segment = _roll(cycles, "segment")
    return {
        "customer": wanted,
        "since": since,
        "cycles": cycles,
        "count": len(cycles),
        "open": sum(1 for cycle in cycles if cycle["open"]),
        "waiting": sum(1 for cycle in cycles if cycle["waiting"]),
        "average_days": round(sum(int(c["days"]) for c in closed) / len(closed), 1)
        if closed
        else 0.0,
        "charged_share": round(100.0 * sum(1 for c in closed if c["charged"]) / len(closed), 1)
        if closed
        else 0.0,
        "by_customer": by_customer,
        "by_carrier": by_carrier,
        "by_month": by_month,
        "by_segment": by_segment,
    }


def _roll(cycles: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    """Turn days and charged share grouped by one column of the cycle."""
    buckets: dict[str, dict[str, Any]] = {}
    for cycle in cycles:
        bucket = buckets.setdefault(
            str(cycle[key]),
            {
                key: str(cycle[key]),
                "cycles": 0,
                "open": 0,
                "days": 0,
                "closed": 0,
                "charged": 0,
                "over_free": 0,
            },
        )
        bucket["cycles"] = int(bucket["cycles"]) + 1
        if cycle["open"]:
            bucket["open"] = int(bucket["open"]) + 1
        if cycle["days"] is None:
            continue
        bucket["closed"] = int(bucket["closed"]) + 1
        bucket["days"] = int(bucket["days"]) + int(cycle["days"])
        bucket["over_free"] = int(bucket["over_free"]) + int(cycle["days_over_free"] or 0)
        if cycle["charged"]:
            bucket["charged"] = int(bucket["charged"]) + 1
    rows = [
        {
            key: bucket[key],
            "cycles": bucket["cycles"],
            "open": bucket["open"],
            "average_days": round(int(bucket["days"]) / int(bucket["closed"]), 1)
            if int(bucket["closed"])
            else 0.0,
            "days_over_free": bucket["over_free"],
            "charged_share": round(100.0 * int(bucket["charged"]) / int(bucket["closed"]), 1)
            if int(bucket["closed"])
            else 0.0,
        }
        for bucket in buckets.values()
    ]
    rows.sort(key=lambda row: (-float(row["average_days"]), str(row[key])))
    return rows


__all__ = ["container_turn"]


def _by_month(cycles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Turn days by the month the box was discharged, so a drift shows up as a drift."""
    buckets: dict[str, dict[str, Any]] = {}
    for cycle in cycles:
        discharged = cycle["discharged_on"]
        if discharged is None:
            continue
        month = str(discharged)[:7]
        bucket = buckets.setdefault(
            month, {"month": month, "cycles": 0, "days": 0, "closed": 0, "charged": 0}
        )
        bucket["cycles"] = int(bucket["cycles"]) + 1
        if cycle["days"] is None:
            continue
        bucket["closed"] = int(bucket["closed"]) + 1
        bucket["days"] = int(bucket["days"]) + int(cycle["days"])
        if cycle["charged"]:
            bucket["charged"] = int(bucket["charged"]) + 1
    rows = [
        {
            "month": bucket["month"],
            "cycles": bucket["cycles"],
            "average_days": round(int(bucket["days"]) / int(bucket["closed"]), 1)
            if int(bucket["closed"])
            else 0.0,
            "charged_share": round(100.0 * int(bucket["charged"]) / int(bucket["closed"]), 1)
            if int(bucket["closed"])
            else 0.0,
        }
        for bucket in buckets.values()
    ]
    rows.sort(key=lambda row: str(row["month"]))
    return rows
