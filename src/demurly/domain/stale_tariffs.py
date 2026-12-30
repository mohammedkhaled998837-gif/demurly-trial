"""Tariffs the desk has not looked at in a year."""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, parse_date
from demurly.store.db import Database
from demurly.store.query import fetch_all


def stale_tariffs(db: Database, *, as_of: str, days: int = 365) -> dict[str, Any]:
    """Active tariffs untouched for longer than the given age.

    A tariff is the desk's price for waiting, and a price set a year ago is a price set
    against a year of costs the desk has since paid. The report is not a claim that the
    tariff is wrong: it is the list somebody should look at before the next renewal.
    """
    day = parse_date(as_of, field="as_of")
    rows = fetch_all(
        db.connection,
        """
        SELECT t.id, t.charge_kind, t.free_days, t.day_basis, t.created_at, t.tiers_json,
               ca.code AS carrier_code, ct.code AS type_code
        FROM tariffs t
        JOIN carriers ca ON ca.id = t.carrier_id
        JOIN container_types ct ON ct.id = t.container_type_id
        WHERE t.active = 1
        ORDER BY t.created_at, t.id
        """,
        {},
    )
    stale: list[dict[str, Any]] = []
    for row in rows:
        set_on = parse_date(str(row["created_at"])[:10], field="created_at")
        age = days_between(set_on, day)
        if age < days:
            continue
        stale.append(
            {
                "tariff": int(row["id"]),
                "carrier": row["carrier_code"],
                "container_type": row["type_code"],
                "kind": row["charge_kind"],
                "free_days": int(row["free_days"]),
                "day_basis": row["day_basis"],
                "set_on": str(row["created_at"])[:10],
                "age_days": age,
            }
        )
    stale.sort(key=lambda entry: (-int(entry["age_days"]), str(entry["carrier"])))
    by_carrier: dict[str, dict[str, Any]] = {}
    for entry in stale:
        bucket = by_carrier.setdefault(
            str(entry["carrier"]), {"carrier": str(entry["carrier"]), "tariffs": 0, "oldest": 0}
        )
        bucket["tariffs"] = int(bucket["tariffs"]) + 1
        bucket["oldest"] = max(int(bucket["oldest"]), int(entry["age_days"]))
    carriers = [
        {
            "carrier": bucket["carrier"],
            "tariffs": bucket["tariffs"],
            "oldest_days": bucket["oldest"],
        }
        for bucket in by_carrier.values()
    ]
    carriers.sort(key=lambda row: (-int(row["oldest_days"]), str(row["carrier"])))
    return {
        "as_of": day.isoformat(),
        "older_than_days": days,
        "tariffs": stale,
        "count": len(stale),
        "oldest_days": max((int(entry["age_days"]) for entry in stale), default=0),
        "by_carrier": carriers,
    }


__all__ = ["stale_tariffs"]
