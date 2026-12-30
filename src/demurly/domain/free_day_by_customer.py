"""Who is getting the free time, and how far off the book they are."""

from __future__ import annotations

from statistics import median
from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def free_day_by_customer(db: Database) -> dict[str, Any]:
    """Free days per account, against the median account's free days.

    Free days are a term of the deal, so an account taking twice the median is either a
    negotiated term somebody forgot to write down or a keying habit that follows the
    customer rather than the tariff. The median is taken over accounts that have any
    free days at all, because a book of many accounts with none would pull it to zero
    and make every term look generous.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT cu.code AS customer, cu.name,
               count(p.id) AS periods,
               coalesce(sum(p.free_days), 0) AS free_days,
               coalesce(sum(p.billable_days), 0) AS billable_days
        FROM charge_periods p
        JOIN bookings b ON b.id = p.booking_id
        JOIN customers cu ON cu.id = b.customer_id
        WHERE p.status <> 'void'
        GROUP BY cu.id
        ORDER BY free_days DESC, cu.code
        """,
        {},
    )
    with_free = [int(row["free_days"]) for row in rows if int(row["free_days"]) > 0]
    typical = float(median(with_free)) if with_free else 0.0
    accounts: list[dict[str, Any]] = []
    for row in rows:
        free = int(row["free_days"])
        billable = int(row["billable_days"])
        accounts.append(
            {
                "customer": row["customer"],
                "periods": int(row["periods"]),
                "free_days": free,
                "billable_days": billable,
                "free_share": round(100.0 * free / (free + billable), 1)
                if free + billable
                else 0.0,
                "times_median": round(free / typical, 1) if typical else 0.0,
            }
        )
    return {
        "accounts": accounts,
        "count": len(accounts),
        "median_free_days": round(typical, 1),
        "free_days": sum(int(row["free_days"]) for row in accounts),
        "over_median": sum(1 for row in accounts if typical and int(row["free_days"]) > typical),
    }


__all__ = ["free_day_by_customer"]
