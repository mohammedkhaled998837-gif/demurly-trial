"""Where the changes land, read from the audit trail."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def audit_entity_mix(db: Database) -> dict[str, Any]:
    """Audit rows grouped by the kind of record they changed.

    A trail that is all invoices is a desk billing; one that is all limits is a desk
    arguing about credit, which is a different month. The last time each kind was
    touched is reported beside the count, because a record nobody has changed in months
    is either settled or forgotten and the desk should know which.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT entity,
               count(*) AS rows,
               count(DISTINCT actor) AS actors,
               max(ts) AS last_at
        FROM audit_log
        GROUP BY entity
        ORDER BY rows DESC, entity
        """,
        {},
    )
    total = sum(int(row["rows"]) for row in rows)
    entities: list[dict[str, Any]] = []
    for row in rows:
        count = int(row["rows"])
        entities.append(
            {
                "entity": row["entity"],
                "rows": count,
                "share": round(100.0 * count / total, 1) if total else 0.0,
                "actors": int(row["actors"]),
                "last_at": row["last_at"],
            }
        )
    return {
        "entities": entities,
        "count": len(entities),
        "rows": total,
        "actors": max((int(row["actors"]) for row in entities), default=0),
    }


__all__ = ["audit_entity_mix"]
