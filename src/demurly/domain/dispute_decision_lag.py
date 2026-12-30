"""How long each decider takes to close an argument."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def dispute_decision_lag(db: Database) -> dict[str, Any]:
    """Decided disputes grouped by who decided them, with the days they took.

    A dispute that sits open is money nobody can bill and nobody can write off, so the
    days between opening and deciding are the desk's own delay rather than the
    customer's. Open disputes are counted apart, because their age is still running
    and averaging them in would flatter whoever is behind.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT coalesce(decided_by, 'not recorded') AS decider,
               count(*) AS decided,
               sum(CAST(julianday(decided_on) - julianday(opened_on) AS INTEGER)) AS days,
               max(CAST(julianday(decided_on) - julianday(opened_on) AS INTEGER)) AS longest
        FROM disputes
        WHERE status <> 'open' AND decided_on IS NOT NULL
        GROUP BY decider
        ORDER BY decided DESC, decider
        """,
        {},
    )
    open_row = fetch_all(
        db.connection,
        """
        SELECT count(*) AS open_disputes,
               coalesce(max(CAST(julianday('now') - julianday(opened_on) AS INTEGER)), 0) AS oldest
        FROM disputes
        WHERE status = 'open'
        """,
        {},
    )
    deciders: list[dict[str, Any]] = []
    for row in rows:
        decided = int(row["decided"])
        days = int(row["days"] or 0)
        deciders.append(
            {
                "decider": row["decider"],
                "decided": decided,
                "average_days": round(days / decided, 1) if decided else 0.0,
                "longest_days": int(row["longest"] or 0),
            }
        )
    return {
        "deciders": deciders,
        "count": len(deciders),
        "decided": sum(int(row["decided"]) for row in deciders),
        "open_disputes": int(open_row[0]["open_disputes"]) if open_row else 0,
        "oldest_open_days": int(open_row[0]["oldest"]) if open_row else 0,
    }


__all__ = ["dispute_decision_lag"]
