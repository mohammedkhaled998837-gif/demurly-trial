"""How much of the fleet has ever had its clock stopped."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def stop_coverage(db: Database) -> dict[str, Any]:
    """Containers carrying at least one stop, against every container on the books.

    A desk that stops the clock on one box in ten is treating it as an exception; one
    that stops a third of them has a rule the paperwork is catching up with. The share
    is the number a manager can compare with last quarter, so it is reported on its own
    beside the count.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT c.number AS container,
               c.status,
               count(s.id) AS stops,
               coalesce(
                   sum(CAST(julianday(s.end_on) - julianday(s.start_on) AS INTEGER) + 1), 0
               ) AS days
        FROM containers c
        LEFT JOIN clock_stops s ON s.container_id = c.id
        GROUP BY c.id
        ORDER BY stops DESC, days DESC, c.number
        """,
        {},
    )
    containers: list[dict[str, Any]] = []
    for row in rows:
        containers.append(
            {
                "container": row["container"],
                "status": row["status"],
                "stops": int(row["stops"]),
                "days": int(row["days"]),
            }
        )
    total = len(containers)
    stopped = sum(1 for row in containers if int(row["stops"]) > 0)
    return {
        "containers": containers,
        "count": total,
        "stopped": stopped,
        "untouched": total - stopped,
        "coverage": round(100.0 * stopped / total, 1) if total else 0.0,
        "days": sum(int(row["days"]) for row in containers),
    }


__all__ = ["stop_coverage"]
