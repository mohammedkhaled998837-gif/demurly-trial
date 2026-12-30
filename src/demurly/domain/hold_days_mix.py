"""How long the stops actually last."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all

BANDS: tuple[tuple[str, int, int | None], ...] = (
    ("same week", 0, 7),
    ("up to a month", 8, 30),
    ("up to a quarter", 31, 90),
    ("beyond a quarter", 91, None),
)


def hold_days_mix(db: Database) -> dict[str, Any]:
    """Released credit holds banded by how many days the account spent stopped.

    A hold lifted inside the week is a nudge and one that stood a quarter is a
    relationship somebody gave up on. Only released holds are counted, because a hold
    still standing has not finished telling its story and would drag every average down.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT CAST(julianday(released_on) - julianday(placed_on) AS INTEGER) AS days
        FROM credit_holds
        WHERE released_on IS NOT NULL
        """,
        {},
    )
    days = [int(row["days"]) for row in rows]
    total = len(days)
    bands: list[dict[str, Any]] = []
    for label, low, high in BANDS:
        picked = [value for value in days if value >= low and (high is None or value <= high)]
        bands.append(
            {
                "band": label,
                "holds": len(picked),
                "share": round(100.0 * len(picked) / total, 1) if total else 0.0,
            }
        )
    return {
        "bands": bands,
        "holds": total,
        "average_days": round(sum(days) / total, 1) if total else 0.0,
        "longest_days": max(days, default=0),
    }


__all__ = ["BANDS", "hold_days_mix"]
