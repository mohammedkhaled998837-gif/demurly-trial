"""The days the clocks were stopped, and what the desk gave up by stopping them.

A stop is the honest half of demurrage: a terminal closure or a customs hold is
not the shipper's fault, and a carrier that bills through it credits it back. The
dishonest half is the same three words typed for every container that ran late,
because a stop with no evidence is a waiver wearing a different name. Grouping the
stops by reason and by who recorded them is how a desk finds out which of its
stops are facts and which are favours.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, parse_date
from demurly.store.db import Database
from demurly.store.query import fetch_all


def clock_stop_report(
    db: Database,
    *,
    since: str | None = None,
    min_days: int = 1,
) -> dict[str, Any]:
    """Stopped days by reason, by customer and by the person who recorded them.

    A stop that covers the same day twice is counted once: two records for one
    closure is a keying mistake, and a report that adds them up would overstate
    the days the desk gave away and understate what it should have billed.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT s.start_on, s.end_on, s.reason, s.created_by, s.charge_kind,
               c.number AS container_number, cu.code AS customer_code, ca.code AS carrier_code
        FROM clock_stops s
        JOIN containers c ON c.id = s.container_id
        JOIN bookings b ON b.id = s.booking_id
        JOIN customers cu ON cu.id = b.customer_id
        JOIN carriers ca ON ca.id = b.carrier_id
        WHERE (:since IS NULL OR s.start_on >= :since)
        ORDER BY s.start_on, s.id
        """,
        {"since": since},
    )
    stops = []
    for row in rows:
        days = days_between(
            parse_date(str(row["start_on"]), field="start_on"),
            parse_date(str(row["end_on"]), field="end_on"),
        )
        stops.append(
            {
                "customer": row["customer_code"],
                "carrier": row["carrier_code"],
                "container": row["container_number"],
                "kind": row["charge_kind"],
                "start_on": row["start_on"],
                "end_on": row["end_on"],
                "days": days,
                "reason": row["reason"],
                "recorded_by": row["created_by"],
            }
        )
    by_reason: dict[str, dict[str, Any]] = {}
    by_customer: dict[str, dict[str, Any]] = {}
    by_recorder: dict[str, dict[str, Any]] = {}
    by_carrier: dict[str, dict[str, Any]] = {}
    by_month: dict[str, dict[str, Any]] = {}
    for stop in stops:
        reason = str(stop["reason"]).strip().lower() or "no reason recorded"
        _bump(by_reason, reason, "reason", stop)
        _bump(by_customer, str(stop["customer"]), "customer", stop)
        _bump(by_recorder, str(stop["recorded_by"]), "recorded_by", stop)
        _bump(by_carrier, str(stop["carrier"]), "carrier", stop)
        _bump(by_month, str(stop["start_on"])[:7], "month", stop)
    reasons = _rows(by_reason, "reason")
    reasons = [row for row in reasons if int(row["days"]) >= min_days]
    customers = _rows(by_customer, "customer")
    recorders = _rows(by_recorder, "recorded_by")
    carriers = _rows(by_carrier, "carrier")
    months = sorted(_rows(by_month, "month"), key=lambda row: str(row["month"]))
    return {
        "since": since,
        "min_days": min_days,
        "stops": stops,
        "count": len(stops),
        "days": sum(int(stop["days"]) for stop in stops),
        "by_reason": reasons,
        "by_customer": customers,
        "by_recorder": recorders,
        "by_carrier": carriers,
        "by_month": months,
    }


def _bump(buckets: dict[str, dict[str, Any]], key: str, label: str, stop: dict[str, Any]) -> None:
    """Add one stop to a bucket, counting the days and the containers behind it."""
    bucket = buckets.setdefault(key, {label: key, "stops": 0, "days": 0, "containers": set()})
    bucket["stops"] = int(bucket["stops"]) + 1
    bucket["days"] = int(bucket["days"]) + int(stop["days"])
    bucket["containers"].add(str(stop["container"]))


def _rows(buckets: dict[str, dict[str, Any]], label: str) -> list[dict[str, Any]]:
    """The buckets as report rows, the longest first."""
    rows = [
        {
            label: bucket[label],
            "stops": bucket["stops"],
            "containers": len(bucket["containers"]),
            "days": bucket["days"],
            "average_days": round(int(bucket["days"]) / int(bucket["stops"]), 1)
            if int(bucket["stops"])
            else 0.0,
        }
        for bucket in buckets.values()
    ]
    rows.sort(key=lambda row: (-int(row["days"]), str(row[label])))
    return rows


__all__ = ["clock_stop_report"]
