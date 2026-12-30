"""Who stops the accounts, and who lets them go."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def hold_by_placer(db: Database) -> dict[str, Any]:
    """Credit holds grouped by the person who placed them.

    Stopping an account is the sharpest thing a credit desk does, so the count per person
    says whether the decision is shared or sits with one chair. The released count beside
    it says whether the same person lets them go again, which is how a hold becomes a
    formality nobody argues about.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT placed_by AS actor,
               count(*) AS holds,
               sum(CASE WHEN released_on IS NULL THEN 1 ELSE 0 END) AS standing,
               count(DISTINCT customer_id) AS customers,
               sum(CASE WHEN released_by = placed_by THEN 1 ELSE 0 END) AS self_released
        FROM credit_holds
        GROUP BY placed_by
        ORDER BY holds DESC, actor
        """,
        {},
    )
    actors: list[dict[str, Any]] = []
    for row in rows:
        holds = int(row["holds"])
        standing = int(row["standing"] or 0)
        actors.append(
            {
                "actor": row["actor"],
                "holds": holds,
                "standing": standing,
                "released": holds - standing,
                "customers": int(row["customers"]),
                "self_released": int(row["self_released"] or 0),
            }
        )
    return {
        "actors": actors,
        "count": len(actors),
        "holds": sum(int(row["holds"]) for row in actors),
        "standing": sum(int(row["standing"]) for row in actors),
        "self_released": sum(int(row["self_released"]) for row in actors),
    }


__all__ = ["hold_by_placer"]
