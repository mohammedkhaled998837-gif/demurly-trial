"""How many rate rows each combination carries, and how many are still live."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def tariff_version_mix(db: Database) -> dict[str, Any]:
    """Tariff rows grouped by carrier, container type and charge kind.

    A combination with six rows and one live is a rate that has been re-keyed five times,
    and one with six rows all live is two people pricing the same box twice. Both are
    worth seeing before the next rate review, so the live count is reported beside the
    total rather than instead of it.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT coalesce(c.code, 'no carrier') AS carrier,
               coalesce(t.code, 'no type') AS container_type,
               r.charge_kind,
               count(*) AS versions,
               sum(CASE WHEN r.active = 1 THEN 1 ELSE 0 END) AS live,
               max(r.created_at) AS latest_at
        FROM tariffs r
        LEFT JOIN carriers c ON c.id = r.carrier_id
        LEFT JOIN container_types t ON t.id = r.container_type_id
        GROUP BY carrier, container_type, r.charge_kind
        ORDER BY versions DESC, carrier, container_type, r.charge_kind
        """,
        {},
    )
    pairs: list[dict[str, Any]] = []
    for row in rows:
        versions = int(row["versions"])
        live = int(row["live"] or 0)
        pairs.append(
            {
                "tariff": f"{row['carrier']} {row['container_type']} {row['charge_kind']}",
                "versions": versions,
                "live": live,
                "retired": versions - live,
                "latest_at": row["latest_at"],
            }
        )
    return {
        "pairs": pairs,
        "count": len(pairs),
        "versions": sum(int(row["versions"]) for row in pairs),
        "live": sum(int(row["live"]) for row in pairs),
        "doubled": sum(1 for row in pairs if int(row["live"]) > 1),
    }


__all__ = ["tariff_version_mix"]
