"""Which carriers' clocks the desk keeps stopping."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def clock_stops_by_carrier(db: Database) -> dict[str, Any]:
    """Clock stops grouped by the carrier the box came in on.

    A stop is usually written against the terminal or the customs queue, but the
    carrier is what the customer paid for and what the desk argues with when the days
    come back. One carrier taking most of the stopped days is a conversation with that
    carrier rather than a note on the file.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT coalesce(c.code, 'not recorded') AS carrier,
               count(*) AS stops,
               count(DISTINCT s.container_id) AS containers,
               coalesce(
                   sum(CAST(julianday(s.end_on) - julianday(s.start_on) AS INTEGER) + 1), 0
               ) AS days
        FROM clock_stops s
        LEFT JOIN containers ct ON ct.id = s.container_id
        LEFT JOIN carriers c ON c.id = ct.carrier_id
        GROUP BY carrier
        ORDER BY days DESC, stops DESC, carrier
        """,
        {},
    )
    total = sum(int(row["days"]) for row in rows)
    carriers: list[dict[str, Any]] = []
    for row in rows:
        days = int(row["days"])
        stops = int(row["stops"])
        carriers.append(
            {
                "carrier": row["carrier"],
                "stops": stops,
                "containers": int(row["containers"]),
                "days": days,
                "average_days": round(days / stops, 1) if stops else 0.0,
                "share_of_days": round(100.0 * days / total, 1) if total else 0.0,
            }
        )
    return {
        "carriers": carriers,
        "count": len(carriers),
        "stops": sum(int(row["stops"]) for row in carriers),
        "days": total,
    }


__all__ = ["clock_stops_by_carrier"]
