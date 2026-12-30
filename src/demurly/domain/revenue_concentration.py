"""How much of the book a handful of accounts carries."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def revenue_concentration(db: Database, *, top: int = 5) -> dict[str, Any]:
    """Live billing per account, largest first, with how few accounts carry the book.

    An account that goes quiet taking a third of the month with it is a different
    business from one that leaves a gap the rest of the list fills. The count of
    accounts needed to reach four fifths of the money is the single number a manager
    can act on, so it is reported beside the top list.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT cu.code AS customer, cu.name,
               count(v.id) AS invoices,
               coalesce(sum(v.total_cents), 0) AS cents
        FROM invoices v
        JOIN customers cu ON cu.id = v.customer_id
        WHERE v.status <> 'void'
        GROUP BY cu.id
        ORDER BY cents DESC, cu.code
        """,
        {},
    )
    grand = sum(int(row["cents"]) for row in rows)
    accounts: list[dict[str, Any]] = []
    running = 0
    enough = 0
    for row in rows:
        cents = int(row["cents"])
        running += cents
        if grand and running * 100 <= grand * 80:
            enough += 1
        accounts.append(
            {
                "customer": row["customer"],
                "invoices": int(row["invoices"]),
                "amount_cents": cents,
                "amount": format_cents(cents),
                "share": round(100.0 * cents / grand, 1) if grand else 0.0,
                "running_share": round(100.0 * running / grand, 1) if grand else 0.0,
            }
        )
    return {
        "accounts": accounts,
        "top": accounts[:top],
        "count": len(accounts),
        "amount_cents": grand,
        "amount": format_cents(grand),
        "accounts_for_four_fifths": enough + 1 if grand else 0,
    }


__all__ = ["revenue_concentration"]
