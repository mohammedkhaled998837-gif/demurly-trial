"""Which actions fill the audit trail."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def audit_action_mix(db: Database) -> dict[str, Any]:
    """Audit rows grouped by the action recorded, busiest first.

    The trail is written by the domain as it goes, so the mix says what the desk spends
    its day doing: a month of write-offs and releases is a month of cleaning up, and one
    of invoice.created is a month of billing. The last time each action ran is reported
    beside the count, because an action nobody has taken in months is either settled or
    forgotten.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT action,
               count(*) AS rows,
               count(DISTINCT actor) AS actors,
               max(ts) AS last_at
        FROM audit_log
        GROUP BY action
        ORDER BY rows DESC, action
        """,
        {},
    )
    total = sum(int(row["rows"]) for row in rows)
    actions: list[dict[str, Any]] = []
    for row in rows:
        count = int(row["rows"])
        actions.append(
            {
                "action": row["action"],
                "rows": count,
                "share": round(100.0 * count / total, 1) if total else 0.0,
                "actors": int(row["actors"]),
                "last_at": row["last_at"],
            }
        )
    return {
        "actions": actions,
        "count": len(actions),
        "rows": total,
    }


__all__ = ["audit_action_mix"]
