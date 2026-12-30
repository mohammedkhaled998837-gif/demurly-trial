"""Invoices far above what the book usually bills."""

from __future__ import annotations

from statistics import median
from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def invoice_outliers(db: Database, *, factor: float = 3.0) -> dict[str, Any]:
    """Live invoices more than the given multiple of the book's median invoice.

    A bill three times the usual one is either a clock that ran for months or a rate
    keyed one place over. Both get argued about when the invoice goes out, so the desk
    wants the list before the customer does.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT v.number AS invoice_number, v.issued_on, v.total_cents, v.status,
               cu.code AS customer_code, cu.credit_limit_cents
        FROM invoices v
        JOIN customers cu ON cu.id = v.customer_id
        WHERE v.status <> 'void'
        ORDER BY v.total_cents DESC, v.number
        """,
        {},
    )
    if not rows:
        return {
            "factor": factor,
            "median_cents": 0,
            "median": format_cents(0),
            "invoices": [],
            "count": 0,
            "amount_cents": 0,
            "amount": format_cents(0),
            "over_limit": 0,
        }
    typical = float(median(int(row["total_cents"]) for row in rows))
    outliers: list[dict[str, Any]] = []
    for row in rows:
        total = int(row["total_cents"])
        if typical <= 0 or total <= typical * factor:
            continue
        limit = int(row["credit_limit_cents"] or 0)
        outliers.append(
            {
                "invoice": row["invoice_number"],
                "customer": row["customer_code"],
                "issued_on": row["issued_on"],
                "amount_cents": total,
                "amount": format_cents(total),
                "times_median": round(total / typical, 1),
                "over_limit": bool(limit) and total > limit,
            }
        )
    total_big = sum(int(entry["amount_cents"]) for entry in outliers)
    return {
        "factor": factor,
        "median_cents": int(typical),
        "median": format_cents(int(typical)),
        "invoices": outliers,
        "count": len(outliers),
        "amount_cents": total_big,
        "amount": format_cents(total_big),
        "over_limit": sum(1 for entry in outliers if entry["over_limit"]),
    }


__all__ = ["invoice_outliers"]
