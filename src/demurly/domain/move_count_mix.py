"""How many moves a box takes, and what the busy ones cost."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all

BANDS: tuple[tuple[str, int, int | None], ...] = (
    ("one move", 1, 1),
    ("two or three", 2, 3),
    ("four to six", 4, 6),
    ("seven or more", 7, None),
)


def move_count_mix(db: Database) -> dict[str, Any]:
    """Containers banded by how many moves were recorded against them.

    A box with seven moves is one that went back and forth, and every move is a gate
    transaction somebody keyed and a chance for the clock to start again. The bands are
    fixed so one month can be put against the next, and a box with no moves at all is
    counted apart rather than dropped, because a box on the books with nothing recorded
    is a record that never got finished.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT c.id, count(m.id) AS moves
        FROM containers c
        LEFT JOIN moves m ON m.container_id = c.id
        GROUP BY c.id
        """,
        {},
    )
    counted = [int(row["moves"]) for row in rows]
    total = len(counted)
    bands: list[dict[str, Any]] = []
    for label, low, high in BANDS:
        picked = [moves for moves in counted if moves >= low and (high is None or moves <= high)]
        bands.append(
            {
                "band": label,
                "containers": len(picked),
                "share": round(100.0 * len(picked) / total, 1) if total else 0.0,
            }
        )
    return {
        "bands": bands,
        "containers": total,
        "moves": sum(counted),
        "average_moves": round(sum(counted) / total, 1) if total else 0.0,
        "quiet_containers": sum(1 for moves in counted if moves == 0),
    }


__all__ = ["BANDS", "move_count_mix"]
