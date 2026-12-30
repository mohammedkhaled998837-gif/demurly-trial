"""Stops recorded from a day before the box landed."""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, parse_date
from demurly.store.db import Database
from demurly.store.query import fetch_all


def stop_backdating(db: Database) -> dict[str, Any]:
    """Stops that start before the discharge they sit on.

    A clock only runs from the day the box came off the ship, so a stop that starts
    earlier is either a wrong date or a stop carried over from the previous cycle.
    Either way the free days it grants are days the clock never ran, and the report
    names the row rather than the reason on it.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT s.id, s.start_on, s.end_on, s.reason, s.created_by, s.charge_kind,
               c.number AS container_number, b.code AS booking_code,
               cu.code AS customer_code,
               (SELECT MIN(m.occurred_on) FROM moves m
                WHERE m.container_id = s.container_id AND m.booking_id = s.booking_id
                  AND m.kind = 'discharge') AS discharged_on
        FROM clock_stops s
        JOIN containers c ON c.id = s.container_id
        JOIN bookings b ON b.id = s.booking_id
        JOIN customers cu ON cu.id = b.customer_id
        ORDER BY s.start_on, s.id
        """,
        {},
    )
    early: list[dict[str, Any]] = []
    for row in rows:
        discharged = row["discharged_on"]
        if discharged is None:
            continue
        start = parse_date(str(row["start_on"]), field="start_on")
        landed = parse_date(str(discharged), field="discharged_on")
        days = days_between(start, landed)
        if days <= 0:
            continue
        early.append(
            {
                "stop": int(row["id"]),
                "container": row["container_number"],
                "booking": row["booking_code"],
                "customer": row["customer_code"],
                "kind": row["charge_kind"],
                "discharged_on": discharged,
                "start_on": row["start_on"],
                "end_on": row["end_on"],
                "days_before": days,
                "reason": str(row["reason"]).strip() or "no reason recorded",
                "recorded_by": row["created_by"],
            }
        )
    early.sort(key=lambda entry: (-int(entry["days_before"]), str(entry["container"])))
    by_recorder: dict[str, dict[str, Any]] = {}
    for entry in early:
        who = str(entry["recorded_by"] or "not recorded")
        bucket = by_recorder.setdefault(who, {"recorded_by": who, "stops": 0, "days": 0})
        bucket["stops"] = int(bucket["stops"]) + 1
        bucket["days"] = int(bucket["days"]) + int(entry["days_before"])
    recorders = [
        {"recorded_by": bucket["recorded_by"], "stops": bucket["stops"], "days": bucket["days"]}
        for bucket in by_recorder.values()
    ]
    recorders.sort(key=lambda row: (-int(row["stops"]), str(row["recorded_by"])))
    return {
        "stops": early,
        "count": len(early),
        "days": sum(int(entry["days_before"]) for entry in early),
        "by_recorder": recorders,
    }


__all__ = ["stop_backdating"]
