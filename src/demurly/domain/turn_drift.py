"""Carriers whose boxes are turning slower this quarter than last."""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, parse_date
from demurly.store.db import Database
from demurly.store.query import fetch_all


def turn_drift(db: Database, *, as_of: str, days: int = 90) -> dict[str, Any]:
    """Turn days per carrier over the last window, against the window before it.

    A carrier whose boxes sit longer than they did last quarter is a carrier whose
    free time the desk priced on older habits, and the difference is the money the
    desk will find at the end of the next clock. Carriers without cycles in both
    windows are left out, because a carrier new to the book has nothing to drift from.
    """
    day = parse_date(as_of, field="as_of")
    rows = fetch_all(
        db.connection,
        """
        SELECT ca.code AS carrier_code,
               (SELECT MIN(m.occurred_on) FROM moves m
                WHERE m.container_id = c.id AND m.booking_id = b.id AND m.kind = 'discharge')
                   AS discharged_on,
               (SELECT MIN(m.occurred_on) FROM moves m
                WHERE m.container_id = c.id AND m.booking_id = b.id AND m.kind = 'empty_return')
                   AS returned_on
        FROM bookings b
        JOIN carriers ca ON ca.id = b.carrier_id
        JOIN containers c ON c.carrier_id = b.carrier_id
        ORDER BY ca.code, b.code, c.number
        """,
        {},
    )
    recent: dict[str, list[int]] = {}
    earlier: dict[str, list[int]] = {}
    for row in rows:
        discharged = row["discharged_on"]
        returned = row["returned_on"]
        if discharged is None or returned is None:
            continue
        start = parse_date(str(discharged), field="discharged_on")
        turn = days_between(start, parse_date(str(returned), field="returned_on"))
        age = days_between(start, day)
        carrier = str(row["carrier_code"])
        if 0 <= age <= days:
            recent.setdefault(carrier, []).append(turn)
        elif days < age <= days * 2:
            earlier.setdefault(carrier, []).append(turn)
    drift: list[dict[str, Any]] = []
    for carrier in sorted(set(recent) & set(earlier)):
        now = recent[carrier]
        before = earlier[carrier]
        now_avg = round(sum(now) / len(now), 1)
        before_avg = round(sum(before) / len(before), 1)
        drift.append(
            {
                "carrier": carrier,
                "cycles_now": len(now),
                "cycles_before": len(before),
                "average_now": now_avg,
                "average_before": before_avg,
                "change_days": round(now_avg - before_avg, 1),
                "change_share": round(100.0 * (now_avg - before_avg) / before_avg, 1)
                if before_avg
                else 0.0,
            }
        )
    drift.sort(key=lambda row: (-float(row["change_days"]), str(row["carrier"])))
    slower = [row for row in drift if float(row["change_days"]) > 0]
    return {
        "as_of": day.isoformat(),
        "window_days": days,
        "carriers": drift,
        "count": len(drift),
        "slower": len(slower),
        "worst_change": round(max((float(row["change_days"]) for row in drift), default=0.0), 1),
    }


__all__ = ["turn_drift"]
