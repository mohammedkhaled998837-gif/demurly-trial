"""Standing credit stops by how long they have stood."""

from __future__ import annotations

from typing import Any

from demurly.domain.bands import band_for, roll_bands
from demurly.domain.dates import days_between, format_date, parse_date
from demurly.store.db import Database
from demurly.store.query import fetch_all

BANDS = ((0, 7, "0-7"), (8, 30, "8-30"), (31, 90, "31-90"), (91, None, "90+"))


def hold_ageing(db: Database, *, as_of: str) -> dict[str, Any]:
    """The stops still standing, by the days they have stood.

    A stop placed last week is a decision somebody is still watching; one standing for
    a quarter is an account nobody has looked at since. The bands say which, and the
    oldest is named so the call has somewhere to start.
    """
    day = parse_date(as_of, field="as_of")
    rows = fetch_all(
        db.connection,
        """
        SELECT h.id, h.placed_on, h.reason, h.placed_by, cu.code AS customer_code
        FROM credit_holds h
        JOIN customers cu ON cu.id = h.customer_id
        WHERE h.released_on IS NULL
        ORDER BY h.placed_on, h.id
        """,
        {},
    )
    holds: list[dict[str, Any]] = []
    for row in rows:
        placed = parse_date(str(row["placed_on"]), field="placed_on")
        days = max(0, days_between(placed, day))
        holds.append(
            {
                "hold": int(row["id"]),
                "customer": row["customer_code"],
                "placed_on": row["placed_on"],
                "placed_by": row["placed_by"],
                "reason": str(row["reason"]).strip() or "no reason recorded",
                "days_standing": days,
                "band": band_for(days, BANDS),
            }
        )
    holds.sort(key=lambda entry: -int(entry["days_standing"]))
    bands = roll_bands(holds, BANDS, count_key="holds")
    by_recorder: dict[str, dict[str, Any]] = {}
    for entry in holds:
        who = str(entry["placed_by"] or "not recorded")
        bucket = by_recorder.setdefault(who, {"placed_by": who, "holds": 0, "days": 0})
        bucket["holds"] = int(bucket["holds"]) + 1
        bucket["days"] = int(bucket["days"]) + int(entry["days_standing"])
    recorders = [
        {"placed_by": bucket["placed_by"], "holds": bucket["holds"], "days": bucket["days"]}
        for bucket in by_recorder.values()
    ]
    recorders.sort(key=lambda row: (-int(row["holds"]), str(row["placed_by"])))
    return {
        "as_of": format_date(day),
        "holds": holds,
        "count": len(holds),
        "oldest_days": max((int(entry["days_standing"]) for entry in holds), default=0),
        "bands": bands,
        "by_recorder": recorders,
    }


__all__ = ["hold_ageing"]
