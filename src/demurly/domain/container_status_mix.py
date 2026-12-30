"""Where the fleet is standing right now."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def container_status_mix(db: Database) -> dict[str, Any]:
    """Containers grouped by the state they are in, with the share of the fleet each is.

    A fleet with a third of its boxes still out is a fleet the desk is paying demurrage
    on, and one where everything has been returned is a fleet with nothing to bill. The
    share is of the containers rather than of the money, because the state is a fact
    about the box and not about the bill.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT status, count(*) AS containers
        FROM containers
        GROUP BY status
        ORDER BY containers DESC, status
        """,
        {},
    )
    total = sum(int(row["containers"]) for row in rows)
    states: list[dict[str, Any]] = []
    for row in rows:
        count = int(row["containers"])
        states.append(
            {
                "status": row["status"],
                "containers": count,
                "share": round(100.0 * count / total, 1) if total else 0.0,
            }
        )
    return {"states": states, "count": len(states), "containers": total}


__all__ = ["container_status_mix"]
