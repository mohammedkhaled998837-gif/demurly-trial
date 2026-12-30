"""How long each kind of argument stays open."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def dispute_age_by_reason(db: Database, *, as_of: str) -> dict[str, Any]:
    """Open disputes grouped by their reason, with the age of the oldest and the average.

    A reason whose arguments stay open twice as long as the rest is a reason nobody can
    decide: either the rule is unclear or the person who would decide it is not on the
    desk. The age is counted from the day the argument opened to the day asked about, so
    the same report run next week shows the drift rather than a frozen number.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT reason,
               count(*) AS disputes,
               sum(CAST(julianday(:as_of) - julianday(opened_on) AS INTEGER)) AS days,
               max(CAST(julianday(:as_of) - julianday(opened_on) AS INTEGER)) AS oldest,
               min(opened_on) AS first_opened
        FROM disputes
        WHERE status = 'open'
        GROUP BY reason
        ORDER BY days DESC, disputes DESC, reason
        """,
        {"as_of": as_of},
    )
    reasons: list[dict[str, Any]] = []
    for row in rows:
        disputes = int(row["disputes"])
        days = int(row["days"] or 0)
        reasons.append(
            {
                "reason": row["reason"],
                "disputes": disputes,
                "average_days": round(days / disputes, 1) if disputes else 0.0,
                "oldest_days": int(row["oldest"] or 0),
                "first_opened": row["first_opened"],
            }
        )
    total = sum(int(row["disputes"]) for row in reasons)
    total_days = sum(float(row["average_days"]) * int(row["disputes"]) for row in reasons)
    return {
        "reasons": reasons,
        "count": len(reasons),
        "disputes": total,
        "average_days": round(total_days / total, 1) if total else 0.0,
        "as_of": as_of,
    }


__all__ = ["dispute_age_by_reason"]
