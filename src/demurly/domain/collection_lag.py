"""How long after the due day the money actually arrives."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def collection_lag(db: Database) -> dict[str, Any]:
    """Days from an invoice's due day to its first receipt, per account.

    An account that pays four days late every month is a customer with a different
    payment run, and one that pays a fortnight late is a customer the desk is lending
    to. Negative days are kept as they are, because a bill paid before its due day is
    the one good news in the report and hiding it would make every account look late.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT cu.code AS customer, cu.name,
               count(DISTINCT v.id) AS invoices,
               sum(
                   CAST(julianday(first_paid.on_day) - julianday(v.due_on) AS INTEGER)
               ) AS days,
               max(
                   CAST(julianday(first_paid.on_day) - julianday(v.due_on) AS INTEGER)
               ) AS worst
        FROM invoices v
        JOIN customers cu ON cu.id = v.customer_id
        JOIN (
            SELECT a.invoice_id, min(p.received_on) AS on_day
            FROM payment_allocations a
            JOIN payments p ON p.id = a.payment_id
            LEFT JOIN payment_reversals r ON r.payment_id = p.id
            WHERE r.id IS NULL
            GROUP BY a.invoice_id
        ) AS first_paid ON first_paid.invoice_id = v.id
        WHERE v.status <> 'void'
        GROUP BY cu.id
        ORDER BY days DESC, cu.code
        """,
        {},
    )
    accounts: list[dict[str, Any]] = []
    for row in rows:
        invoices = int(row["invoices"])
        days = int(row["days"] or 0)
        accounts.append(
            {
                "customer": row["customer"],
                "invoices": invoices,
                "average_days": round(days / invoices, 1) if invoices else 0.0,
                "worst_days": int(row["worst"] or 0),
            }
        )
    settled = sum(int(row["invoices"]) for row in accounts)
    total_days = sum(float(row["average_days"]) * int(row["invoices"]) for row in accounts)
    return {
        "accounts": accounts,
        "count": len(accounts),
        "invoices": settled,
        "average_days": round(total_days / settled, 1) if settled else 0.0,
        "late_accounts": sum(1 for row in accounts if float(row["average_days"]) > 0),
    }


__all__ = ["collection_lag"]
