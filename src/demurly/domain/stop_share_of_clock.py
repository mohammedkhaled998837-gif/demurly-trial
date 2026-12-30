"""How much of each clock the stops took off the bill."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def stop_share_of_clock(db: Database) -> dict[str, Any]:
    """Stopped days against the elapsed days of each charge kind.

    A kind whose clock is stopped a fifth of the time is a kind the desk is arguing
    about rather than billing, and the share is what makes the two comparable: a kind
    that runs long and stops long is not the same trouble as one that runs short and
    stops on most of it.
    """
    periods = fetch_all(
        db.connection,
        """
        SELECT charge_kind, coalesce(sum(elapsed_days), 0) AS elapsed_days
        FROM charge_periods
        WHERE status <> 'void'
        GROUP BY charge_kind
        """,
        {},
    )
    stops = fetch_all(
        db.connection,
        """
        SELECT charge_kind,
               count(*) AS stops,
               coalesce(
                   sum(CAST(julianday(end_on) - julianday(start_on) AS INTEGER) + 1), 0
               ) AS days
        FROM clock_stops
        GROUP BY charge_kind
        """,
        {},
    )
    by_stop = {row["charge_kind"]: row for row in stops}
    kinds: list[dict[str, Any]] = []
    for row in periods:
        kind = row["charge_kind"]
        elapsed = int(row["elapsed_days"])
        stop = by_stop.get(kind)
        days = int(stop["days"]) if stop else 0
        kinds.append(
            {
                "kind": kind,
                "elapsed_days": elapsed,
                "stopped_days": days,
                "stops": int(stop["stops"]) if stop else 0,
                "stopped_share": round(100.0 * days / elapsed, 1) if elapsed else 0.0,
                "billed_days": max(elapsed - days, 0),
            }
        )
    kinds.sort(key=lambda row: (-float(row["stopped_share"]), str(row["kind"])))
    elapsed_total = sum(int(row["elapsed_days"]) for row in kinds)
    stopped_total = sum(int(row["stopped_days"]) for row in kinds)
    return {
        "kinds": kinds,
        "count": len(kinds),
        "elapsed_days": elapsed_total,
        "stopped_days": stopped_total,
        "stopped_share": round(100.0 * stopped_total / elapsed_total, 1) if elapsed_total else 0.0,
    }


__all__ = ["stop_share_of_clock"]
