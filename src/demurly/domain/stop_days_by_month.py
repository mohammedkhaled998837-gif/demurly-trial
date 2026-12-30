"""The stopped days month by month."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def stop_days_by_month(db: Database, *, months: int = 6) -> dict[str, Any]:
    """Clock stops counted by the month they started in, newest month first.

    A month with twice the usual stopped days is a month something changed at the
    terminal or in customs, and the count is the only record of it once the notes are
    filed. Only the last few months are shown, because a running total of every stop
    ever written says nothing about now.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT substr(start_on, 1, 7) AS month,
               count(*) AS stops,
               count(DISTINCT container_id) AS containers,
               coalesce(
                   sum(CAST(julianday(end_on) - julianday(start_on) AS INTEGER) + 1), 0
               ) AS days
        FROM clock_stops
        GROUP BY month
        ORDER BY month DESC
        """,
        {},
    )
    kept = rows[: max(months, 1)]
    months_out: list[dict[str, Any]] = []
    for row in kept:
        stops = int(row["stops"])
        days = int(row["days"])
        months_out.append(
            {
                "month": row["month"],
                "stops": stops,
                "containers": int(row["containers"]),
                "days": days,
                "average_days": round(days / stops, 1) if stops else 0.0,
            }
        )
    busiest = max(months_out, key=lambda row: int(row["days"]), default=None)
    return {
        "months": months_out,
        "count": len(months_out),
        "stops": sum(int(row["stops"]) for row in months_out),
        "days": sum(int(row["days"]) for row in months_out),
        "busiest_month": busiest["month"] if busiest else "",
    }


__all__ = ["stop_days_by_month"]
