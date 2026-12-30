"""How often each account actually sends money."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def payment_frequency(db: Database) -> dict[str, Any]:
    """Receipts per account, with how many months they came in and how far apart.

    An account paying once a quarter is a customer on a schedule and one paying eight
    times a month is a customer paying what it can when it can; both are fine, but they
    are chased differently. Reversed receipts are left out, because a withdrawal is not
    money that arrived.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT cu.code AS customer,
               count(p.id) AS receipts,
               count(DISTINCT substr(p.received_on, 1, 7)) AS months,
               coalesce(sum(p.amount_cents), 0) AS cents,
               min(p.received_on) AS first_on,
               max(p.received_on) AS last_on
        FROM payments p
        JOIN customers cu ON cu.id = p.customer_id
        LEFT JOIN payment_reversals r ON r.payment_id = p.id
        WHERE r.id IS NULL
        GROUP BY cu.id
        ORDER BY receipts DESC, cu.code
        """,
        {},
    )
    accounts: list[dict[str, Any]] = []
    for row in rows:
        receipts = int(row["receipts"])
        months = int(row["months"])
        cents = int(row["cents"])
        accounts.append(
            {
                "customer": row["customer"],
                "receipts": receipts,
                "months": months,
                "per_month": round(receipts / months, 1) if months else 0.0,
                "amount_cents": cents,
                "amount": format_cents(cents),
                "average": format_cents(round(cents / receipts)) if receipts else format_cents(0),
                "first_on": row["first_on"],
                "last_on": row["last_on"],
            }
        )
    total_cents = sum(int(row["amount_cents"]) for row in accounts)
    return {
        "accounts": accounts,
        "count": len(accounts),
        "receipts": sum(int(row["receipts"]) for row in accounts),
        "amount_cents": total_cents,
        "amount": format_cents(total_cents),
    }


__all__ = ["payment_frequency"]
