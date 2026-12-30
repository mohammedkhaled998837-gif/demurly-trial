"""Which accounts the goodwill goes to."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def waiver_by_customer(db: Database) -> dict[str, Any]:
    """Goodwill waivers grouped by the account they were given to.

    Goodwill is supposed to be spread thinly and given where it keeps a customer, so one
    account taking most of it is either a rate that is wrong for that account or a
    relationship somebody is managing by giving money away. The share is of the waived
    money, not of the bills.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT cu.code AS customer, cu.name,
               count(w.id) AS waivers,
               coalesce(sum(w.amount_cents), 0) AS cents,
               count(DISTINCT p.id) AS periods
        FROM period_waivers w
        JOIN charge_periods p ON p.id = w.period_id
        JOIN bookings b ON b.id = p.booking_id
        JOIN customers cu ON cu.id = b.customer_id
        GROUP BY cu.id
        ORDER BY cents DESC, cu.code
        """,
        {},
    )
    total = sum(int(row["cents"]) for row in rows)
    accounts: list[dict[str, Any]] = []
    for row in rows:
        cents = int(row["cents"])
        waivers = int(row["waivers"])
        accounts.append(
            {
                "customer": row["customer"],
                "waivers": waivers,
                "periods": int(row["periods"]),
                "amount_cents": cents,
                "amount": format_cents(cents),
                "average": format_cents(round(cents / waivers)) if waivers else format_cents(0),
                "share": round(100.0 * cents / total, 1) if total else 0.0,
            }
        )
    return {
        "accounts": accounts,
        "count": len(accounts),
        "waivers": sum(int(row["waivers"]) for row in accounts),
        "amount_cents": total,
        "amount": format_cents(total),
    }


__all__ = ["waiver_by_customer"]
