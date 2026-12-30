"""Active tariffs whose tiers price a day at nothing."""

from __future__ import annotations

import json
from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def tariff_zero_rates(db: Database) -> dict[str, Any]:
    """Active tariffs with a zero rate in a tier that covers real days.

    A tariff is a ladder of tiers and each one carries a rate. A tier that prices a
    day at nothing is either a deliberate free band or a rate keyed as zero, and the
    difference shows up months later as bills that came out at nothing. The report
    names the row so the desk can say which it meant.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT t.id, t.charge_kind, t.free_days, t.day_basis, t.tiers_json,
               ca.code AS carrier_code, ct.code AS type_code
        FROM tariffs t
        JOIN carriers ca ON ca.id = t.carrier_id
        JOIN container_types ct ON ct.id = t.container_type_id
        WHERE t.active = 1
        ORDER BY ca.code, ct.code, t.charge_kind
        """,
        {},
    )
    zeroed: list[dict[str, Any]] = []
    for row in rows:
        tiers = json.loads(str(row["tiers_json"]))
        free_tiers: list[dict[str, Any]] = []
        for index, tier in enumerate(tiers):
            if int(tier.get("per_day_cents", 0)) != 0:
                continue
            free_tiers.append(
                {
                    "tier": index + 1,
                    "from_day": tier.get("from_day"),
                    "to_day": tier.get("to_day"),
                }
            )
        if not free_tiers:
            continue
        zeroed.append(
            {
                "tariff": int(row["id"]),
                "carrier": row["carrier_code"],
                "container_type": row["type_code"],
                "kind": row["charge_kind"],
                "free_days": int(row["free_days"]),
                "day_basis": row["day_basis"],
                "zero_tiers": free_tiers,
                "tiers": len(tiers),
            }
        )
    by_carrier: dict[str, dict[str, Any]] = {}
    for entry in zeroed:
        bucket = by_carrier.setdefault(
            str(entry["carrier"]), {"carrier": str(entry["carrier"]), "tariffs": 0}
        )
        bucket["tariffs"] = int(bucket["tariffs"]) + 1
    carriers = [
        {"carrier": bucket["carrier"], "tariffs": bucket["tariffs"]}
        for bucket in by_carrier.values()
    ]
    carriers.sort(key=lambda row: (-int(row["tariffs"]), str(row["carrier"])))
    return {
        "tariffs": zeroed,
        "count": len(zeroed),
        "tiers": sum(len(entry["zero_tiers"]) for entry in zeroed),
        "by_carrier": carriers,
    }


__all__ = ["tariff_zero_rates"]
