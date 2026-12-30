"""What the gate actually did, read by the kind of move."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def move_kind_mix(db: Database) -> dict[str, Any]:
    """Moves grouped by their kind, busiest first.

    Every move is one gate transaction somebody keyed, so the mix says what the terminal
    spends its day on: a month of discharges is a month of ships arriving, and one of
    empty returns is a month of boxes going back. The share is of the moves, because the
    count of a kind only means something beside the others.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT kind,
               count(*) AS moves,
               count(DISTINCT container_id) AS containers,
               min(occurred_on) AS first_on,
               max(occurred_on) AS last_on
        FROM moves
        GROUP BY kind
        ORDER BY moves DESC, kind
        """,
        {},
    )
    total = sum(int(row["moves"]) for row in rows)
    kinds: list[dict[str, Any]] = []
    for row in rows:
        moves = int(row["moves"])
        kinds.append(
            {
                "kind": row["kind"],
                "moves": moves,
                "containers": int(row["containers"]),
                "share": round(100.0 * moves / total, 1) if total else 0.0,
                "first_on": row["first_on"],
                "last_on": row["last_on"],
            }
        )
    return {"kinds": kinds, "count": len(kinds), "moves": total}


__all__ = ["move_kind_mix"]
