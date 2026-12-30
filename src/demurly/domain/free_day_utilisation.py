"""The clocks the free days swallowed whole."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def free_day_utilisation(db: Database) -> dict[str, Any]:
    """Periods where the free days covered the whole clock, by charge kind.

    A period with nothing billable is not a discount, it is a clock the tariff's free
    days swallowed whole, and a kind where that happens often is a free-day count keyed
    too high. The share is of the periods, not of the days, because one long clock that
    happens to fit inside the free days is not the same as many short ones.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT charge_kind,
               count(*) AS periods,
               sum(CASE WHEN billable_days = 0 THEN 1 ELSE 0 END) AS fully_free,
               coalesce(sum(CASE WHEN billable_days = 0 THEN elapsed_days ELSE 0 END), 0) AS days,
               coalesce(sum(free_days), 0) AS free_days
        FROM charge_periods
        WHERE status <> 'void'
        GROUP BY charge_kind
        ORDER BY fully_free DESC, charge_kind
        """,
        {},
    )
    kinds: list[dict[str, Any]] = []
    for row in rows:
        periods = int(row["periods"])
        free = int(row["fully_free"])
        kinds.append(
            {
                "kind": row["charge_kind"],
                "periods": periods,
                "fully_free": free,
                "free_share": round(100.0 * free / periods, 1) if periods else 0.0,
                "free_days": int(row["free_days"]),
                "swallowed_days": int(row["days"]),
            }
        )
    total = sum(int(row["periods"]) for row in kinds)
    free_total = sum(int(row["fully_free"]) for row in kinds)
    return {
        "kinds": kinds,
        "count": len(kinds),
        "periods": total,
        "fully_free": free_total,
        "free_share": round(100.0 * free_total / total, 1) if total else 0.0,
        "billable": format_cents(
            sum(int(row["periods"]) - int(row["fully_free"]) for row in kinds)
        ),
    }


__all__ = ["free_day_utilisation"]
