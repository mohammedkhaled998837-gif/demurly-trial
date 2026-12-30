"""How the payment plans are cut up."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def plan_size_mix(db: Database) -> dict[str, Any]:
    """Instalment plans grouped by how many parts they were cut into.

    A plan in two parts is a customer buying a fortnight and one in twelve is a customer
    the desk has decided to carry for a year, and the two are reviewed differently. Open
    plans are counted apart from the cancelled ones, because a cancelled plan is a
    decision that was taken back rather than a schedule the desk is living with.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT parts,
               count(*) AS plans,
               sum(CASE WHEN cancelled_on IS NULL THEN 1 ELSE 0 END) AS open_plans,
               coalesce(sum(cents), 0) AS cents
        FROM (
            SELECT p.id, p.cancelled_on, count(i.id) AS parts,
                   coalesce(sum(i.amount_cents), 0) AS cents
            FROM instalment_plans p
            LEFT JOIN instalments i ON i.plan_id = p.id
            GROUP BY p.id
        )
        GROUP BY parts
        ORDER BY parts
        """,
        {},
    )
    plans: list[dict[str, Any]] = []
    for row in rows:
        parts = int(row["parts"])
        count = int(row["plans"])
        plans.append(
            {
                "parts": parts,
                "plans": count,
                "open": int(row["open_plans"] or 0),
                "amount_cents": int(row["cents"]),
                "amount": format_cents(int(row["cents"])),
            }
        )
    total = sum(int(row["plans"]) for row in plans)
    return {
        "plans": plans,
        "count": len(plans),
        "total": total,
        "open": sum(int(row["open"]) for row in plans),
        "amount_cents": sum(int(row["amount_cents"]) for row in plans),
        "amount": format_cents(sum(int(row["amount_cents"]) for row in plans)),
    }


__all__ = ["plan_size_mix"]
