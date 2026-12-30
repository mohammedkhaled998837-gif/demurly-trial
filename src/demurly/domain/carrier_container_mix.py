"""Whose boxes the desk is actually holding."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def carrier_container_mix(db: Database) -> dict[str, Any]:
    """Containers grouped by carrier and type, with what share of the fleet each is.

    A fleet that is nine tenths one carrier is a desk with one relationship to keep, and
    one that is spread across five is a desk with five rate sheets to key. The type
    split matters as much as the carrier, because a forty-foot box and a twenty-foot one
    are two different tariffs and two different terminals.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT coalesce(c.code, 'not recorded') AS carrier,
               coalesce(t.code, 'no type') AS container_type,
               count(*) AS containers,
               sum(CASE WHEN k.status = 'returned' THEN 1 ELSE 0 END) AS returned
        FROM containers k
        LEFT JOIN carriers c ON c.id = k.carrier_id
        LEFT JOIN container_types t ON t.id = k.type_id
        GROUP BY carrier, container_type
        ORDER BY containers DESC, carrier, container_type
        """,
        {},
    )
    total = sum(int(row["containers"]) for row in rows)
    pairs: list[dict[str, Any]] = []
    for row in rows:
        count = int(row["containers"])
        pairs.append(
            {
                "carrier": row["carrier"],
                "container_type": row["container_type"],
                "containers": count,
                "returned": int(row["returned"] or 0),
                "share": round(100.0 * count / total, 1) if total else 0.0,
            }
        )
    carriers = sorted({str(row["carrier"]) for row in pairs})
    return {
        "pairs": pairs,
        "count": len(pairs),
        "carriers": carriers,
        "containers": total,
    }


__all__ = ["carrier_container_mix"]
