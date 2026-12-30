"""Why accounts were stopped, and how long each reason kept them stopped."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def hold_reasons(db: Database) -> dict[str, Any]:
    """Credit holds grouped by the reason written when the account was stopped.

    One reason holding most of the accounts is a policy doing the work a conversation
    should do, and a reason whose holds are released within days is one the desk
    already knows how to close. The days are counted on released holds only, so the
    average is not dragged down by whatever is standing today.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT reason,
               count(*) AS holds,
               sum(CASE WHEN released_on IS NULL THEN 1 ELSE 0 END) AS standing,
               count(DISTINCT customer_id) AS customers,
               sum(CASE WHEN released_on IS NOT NULL
                        THEN CAST(julianday(released_on) - julianday(placed_on) AS INTEGER)
                        ELSE 0 END) AS days
        FROM credit_holds
        GROUP BY reason
        ORDER BY holds DESC, reason
        """,
        {},
    )
    reasons: list[dict[str, Any]] = []
    for row in rows:
        holds = int(row["holds"])
        standing = int(row["standing"])
        released = holds - standing
        days = int(row["days"])
        reasons.append(
            {
                "reason": row["reason"],
                "holds": holds,
                "standing": standing,
                "released": released,
                "customers": int(row["customers"]),
                "average_days": round(days / released, 1) if released else 0.0,
            }
        )
    return {
        "reasons": reasons,
        "count": len(reasons),
        "holds": sum(int(row["holds"]) for row in reasons),
        "standing": sum(int(row["standing"]) for row in reasons),
    }


__all__ = ["hold_reasons"]
