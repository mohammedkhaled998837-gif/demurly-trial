"""Which carrier's boxes get stopped, and for what."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def stop_reason_by_carrier(db: Database) -> dict[str, Any]:
    """Clock stops cross-tabbed by carrier and reason.

    The reason alone says what goes wrong and the carrier alone says whose boxes it
    happens to; together they say who to call. A reason that only ever appears on one
    carrier's boxes is that carrier's process, not the terminal's, and the desk can stop
    writing it up as a general delay.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT coalesce(c.code, 'not recorded') AS carrier,
               s.reason,
               count(*) AS stops,
               coalesce(
                   sum(CAST(julianday(s.end_on) - julianday(s.start_on) AS INTEGER) + 1), 0
               ) AS days
        FROM clock_stops s
        LEFT JOIN containers ct ON ct.id = s.container_id
        LEFT JOIN carriers c ON c.id = ct.carrier_id
        GROUP BY carrier, s.reason
        ORDER BY days DESC, stops DESC, carrier, s.reason
        """,
        {},
    )
    total = sum(int(row["days"]) for row in rows)
    pairs: list[dict[str, Any]] = []
    for row in rows:
        days = int(row["days"])
        stops = int(row["stops"])
        pairs.append(
            {
                "carrier": row["carrier"],
                "reason": row["reason"],
                "stops": stops,
                "days": days,
                "average_days": round(days / stops, 1) if stops else 0.0,
                "share_of_days": round(100.0 * days / total, 1) if total else 0.0,
            }
        )
    carriers = sorted({str(row["carrier"]) for row in pairs})
    return {
        "pairs": pairs,
        "count": len(pairs),
        "carriers": carriers,
        "stops": sum(int(row["stops"]) for row in pairs),
        "days": total,
    }


__all__ = ["stop_reason_by_carrier"]
