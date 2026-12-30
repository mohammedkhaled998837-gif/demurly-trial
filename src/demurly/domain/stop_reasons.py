"""The reasons the clock was stopped, and how much time each one took."""

from __future__ import annotations

from demurly.domain.report_types import StopReasonReport, StopReasonRow
from demurly.store.db import Database
from demurly.store.query import fetch_all


def stop_reasons(db: Database) -> StopReasonReport:
    """Clock stops grouped by the reason written on them.

    A desk that stops the clock for one reason nine times out of ten is not arguing
    with customers, it is arguing with that reason: a terminal that closes, a customs
    queue, a carrier that misses the slot. The count matters less than the days,
    because days are what the stop took off the bill.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT reason,
               count(*) AS stops,
               count(DISTINCT container_id) AS containers,
               sum(CAST(julianday(end_on) - julianday(start_on) AS INTEGER) + 1) AS days
        FROM clock_stops
        GROUP BY reason
        ORDER BY days DESC, stops DESC, reason
        """,
        {},
    )
    total_days = sum(int(row["days"]) for row in rows)
    reasons: list[StopReasonRow] = []
    for row in rows:
        days = int(row["days"])
        stops = int(row["stops"])
        reasons.append(
            {
                "reason": row["reason"],
                "stops": stops,
                "days": days,
                "average_days": round(days / stops, 1) if stops else 0.0,
                "containers": int(row["containers"]),
                "share_of_days": round(100.0 * days / total_days, 1) if total_days else 0.0,
            }
        )
    return {
        "reasons": reasons,
        "count": len(reasons),
        "stops": sum(int(row["stops"]) for row in reasons),
        "days": total_days,
    }


__all__ = ["stop_reasons"]
