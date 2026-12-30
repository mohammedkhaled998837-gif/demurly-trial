"""What each person did, month by month, from the audit trail."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def audit_activity(db: Database, *, months: int = 6) -> dict[str, Any]:
    """Audit rows counted per actor per month, newest month first.

    The trail already records who did what; read as a count it answers a different
    question, which is whether one person is carrying the desk alone or whether a
    change went in without anybody noticing who made it. Only the last few months are
    read, because a running total of everything ever recorded says nothing about now.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT substr(ts, 1, 7) AS month, actor, count(*) AS actions
        FROM audit_log
        GROUP BY month, actor
        ORDER BY month DESC, actions DESC, actor
        """,
        {},
    )
    seen: list[str] = []
    for row in rows:
        if row["month"] not in seen:
            seen.append(row["month"])
    keep = set(seen[: max(months, 1)])
    per_month: list[dict[str, Any]] = []
    actors: dict[str, int] = {}
    for row in rows:
        if row["month"] not in keep:
            continue
        per_month.append(
            {"month": row["month"], "actor": row["actor"], "actions": int(row["actions"])}
        )
        actors[row["actor"]] = actors.get(row["actor"], 0) + int(row["actions"])
    busiest = sorted(actors.items(), key=lambda item: (-item[1], item[0]))
    return {
        "months": [month for month in seen if month in keep],
        "rows": per_month,
        "actors": [{"actor": name, "actions": count} for name, count in busiest],
        "actions": sum(actors.values()),
    }


__all__ = ["audit_activity"]
