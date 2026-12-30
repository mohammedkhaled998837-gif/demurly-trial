"""What the free days on each kind of clock are worth."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def free_day_cost(db: Database) -> dict[str, Any]:
    """Free days per charge kind, priced at the kind's own average day.

    A free day is not free: it is a day the clock ran and nothing was billed for. The
    day is priced from what the kind actually earned per billable day, which is the
    only rate the book can defend, and a kind whose free days outweigh its billed ones
    is a tariff giving the box away.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT charge_kind,
               count(*) AS periods,
               coalesce(sum(free_days), 0) AS free_days,
               coalesce(sum(billable_days), 0) AS billable_days,
               coalesce(sum(amount_cents), 0) AS cents
        FROM charge_periods
        WHERE status <> 'void'
        GROUP BY charge_kind
        ORDER BY free_days DESC, charge_kind
        """,
        {},
    )
    kinds: list[dict[str, Any]] = []
    for row in rows:
        billable = int(row["billable_days"])
        free = int(row["free_days"])
        cents = int(row["cents"])
        per_day = round(cents / billable) if billable else 0
        given = per_day * free
        kinds.append(
            {
                "kind": row["charge_kind"],
                "periods": int(row["periods"]),
                "free_days": free,
                "billable_days": billable,
                "free_share": round(100.0 * free / (free + billable), 1)
                if free + billable
                else 0.0,
                "day_rate": format_cents(per_day),
                "given_away_cents": given,
                "given_away": format_cents(given),
            }
        )
    total = sum(int(row["given_away_cents"]) for row in kinds)
    return {
        "kinds": kinds,
        "count": len(kinds),
        "free_days": sum(int(row["free_days"]) for row in kinds),
        "given_away_cents": total,
        "given_away": format_cents(total),
    }


__all__ = ["free_day_cost"]
