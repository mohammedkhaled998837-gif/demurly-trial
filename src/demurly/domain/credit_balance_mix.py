"""Money the customers have left with the desk."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store import receipts
from demurly.store.db import Database
from demurly.store.query import fetch_all


def credit_balance_mix(db: Database) -> dict[str, Any]:
    """Receipts sitting on account, per customer, largest first.

    A credit balance is the customer's money in the desk's hands: it cannot be spent,
    it has to be applied to a bill or handed back. The report names who is holding some,
    because a balance nobody notices is the one that turns into an argument at the year
    end.
    """
    conn = db.connection
    rows = fetch_all(
        conn,
        """
        SELECT id, code, name FROM customers ORDER BY code
        """,
        {},
    )
    accounts: list[dict[str, Any]] = []
    for row in rows:
        cents = receipts.credit_balance_cents(conn, int(row["id"]))
        if cents <= 0:
            continue
        accounts.append(
            {
                "customer": row["code"],
                "name": row["name"],
                "balance_cents": cents,
                "balance": format_cents(cents),
            }
        )
    accounts.sort(key=lambda entry: (-int(entry["balance_cents"]), str(entry["customer"])))
    total = sum(int(entry["balance_cents"]) for entry in accounts)
    return {
        "accounts": accounts,
        "count": len(accounts),
        "balance_cents": total,
        "balance": format_cents(total),
    }


__all__ = ["credit_balance_mix"]
