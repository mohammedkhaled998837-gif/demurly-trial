"""Which accounts keep getting stopped."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def hold_customer_mix(db: Database) -> dict[str, Any]:
    """Credit holds grouped by account, with the days each account has spent stopped.

    A policy that stops one account four times is not a policy, it is an account the
    desk keeps forgetting to fix. The days are counted on released holds only, because
    a hold still standing has not finished telling its story.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT cu.code AS customer, cu.name,
               count(h.id) AS holds,
               sum(CASE WHEN h.released_on IS NULL THEN 1 ELSE 0 END) AS standing,
               sum(CASE WHEN h.released_on IS NOT NULL
                        THEN CAST(julianday(h.released_on) - julianday(h.placed_on) AS INTEGER)
                        ELSE 0 END) AS days,
               max(h.placed_on) AS last_placed
        FROM credit_holds h
        JOIN customers cu ON cu.id = h.customer_id
        GROUP BY cu.id
        ORDER BY holds DESC, days DESC, cu.code
        """,
        {},
    )
    accounts: list[dict[str, Any]] = []
    for row in rows:
        holds = int(row["holds"])
        standing = int(row["standing"])
        released = holds - standing
        days = int(row["days"] or 0)
        accounts.append(
            {
                "customer": row["customer"],
                "holds": holds,
                "standing": standing,
                "released": released,
                "average_days": round(days / released, 1) if released else 0.0,
                "last_placed": row["last_placed"],
            }
        )
    return {
        "accounts": accounts,
        "count": len(accounts),
        "holds": sum(int(row["holds"]) for row in accounts),
        "standing": sum(int(row["standing"]) for row in accounts),
        "repeat_accounts": sum(1 for row in accounts if int(row["holds"]) > 1),
    }


__all__ = ["hold_customer_mix"]
