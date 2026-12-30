"""Who writes the stops, and how much time each of them takes off."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def stop_by_actor(db: Database) -> dict[str, Any]:
    """Clock stops grouped by the person who recorded them.

    A stop is a judgement about who carries the day, so one person recording most of them
    is either the one who watches the terminal or the one who is generous with the
    carrier's money. The days are reported beside the count because one long stop is a
    different act from ten short ones.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT created_by AS actor,
               count(*) AS stops,
               count(DISTINCT container_id) AS containers,
               coalesce(
                   sum(CAST(julianday(end_on) - julianday(start_on) AS INTEGER) + 1), 0
               ) AS days
        FROM clock_stops
        GROUP BY created_by
        ORDER BY days DESC, stops DESC, created_by
        """,
        {},
    )
    total = sum(int(row["days"]) for row in rows)
    actors: list[dict[str, Any]] = []
    for row in rows:
        days = int(row["days"])
        stops = int(row["stops"])
        actors.append(
            {
                "actor": row["actor"],
                "stops": stops,
                "containers": int(row["containers"]),
                "days": days,
                "average_days": round(days / stops, 1) if stops else 0.0,
                "share_of_days": round(100.0 * days / total, 1) if total else 0.0,
            }
        )
    return {
        "actors": actors,
        "count": len(actors),
        "stops": sum(int(row["stops"]) for row in actors),
        "days": total,
    }


__all__ = ["stop_by_actor"]
