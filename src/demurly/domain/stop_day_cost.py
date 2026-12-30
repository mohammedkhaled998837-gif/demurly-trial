"""What the stopped days were worth at the kind's own rate."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def stop_day_cost(db: Database) -> dict[str, Any]:
    """Stopped days per charge kind, priced at what the kind actually earned a day.

    A stopped day is a day the clock ran and the bill did not, so it is priced from what
    the kind earned per billable day rather than from the tariff's first tier, which is
    the only rate the book can defend. A kind where the stops cost more than a tenth of
    its billing is a kind the desk is giving away by accident.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT p.charge_kind,
               coalesce(sum(p.billable_days), 0) AS billable_days,
               coalesce(sum(p.amount_cents), 0) AS cents
        FROM charge_periods p
        WHERE p.status <> 'void'
        GROUP BY p.charge_kind
        """,
        {},
    )
    stops = fetch_all(
        db.connection,
        """
        SELECT charge_kind,
               coalesce(
                   sum(CAST(julianday(end_on) - julianday(start_on) AS INTEGER) + 1), 0
               ) AS days
        FROM clock_stops
        GROUP BY charge_kind
        """,
        {},
    )
    by_stop = {row["charge_kind"]: int(row["days"]) for row in stops}
    kinds: list[dict[str, Any]] = []
    for row in rows:
        billable = int(row["billable_days"])
        cents = int(row["cents"])
        days = by_stop.get(row["charge_kind"], 0)
        per_day = round(cents / billable) if billable else 0
        lost = per_day * days
        kinds.append(
            {
                "kind": row["charge_kind"],
                "stopped_days": days,
                "day_rate": format_cents(per_day),
                "lost_cents": lost,
                "lost": format_cents(lost),
                "billed": format_cents(cents),
                "lost_share": round(100.0 * lost / cents, 1) if cents else 0.0,
            }
        )
    kinds.sort(key=lambda row: (-int(row["lost_cents"]), str(row["kind"])))
    total = sum(int(row["lost_cents"]) for row in kinds)
    return {
        "kinds": kinds,
        "count": len(kinds),
        "stopped_days": sum(int(row["stopped_days"]) for row in kinds),
        "lost_cents": total,
        "lost": format_cents(total),
    }


__all__ = ["stop_day_cost"]
