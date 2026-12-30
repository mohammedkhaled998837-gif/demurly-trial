"""Who gets a discount, and how much of the bill it takes."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def invoice_discount_mix(db: Database) -> dict[str, Any]:
    """Invoices carrying a discount, per account, with what it took off the bill.

    A discount is a term agreed once and applied to every bill since, so an account
    whose discount takes a tenth of its billing is a negotiation somebody should look
    at again. The share is of the subtotal, because a discount is always a share of
    what the bill would have been before it.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT cu.code AS customer,
               count(v.id) AS invoices,
               coalesce(sum(v.discount_cents), 0) AS discount_cents,
               coalesce(sum(v.subtotal_cents), 0) AS subtotal_cents
        FROM invoices v
        JOIN customers cu ON cu.id = v.customer_id
        WHERE v.status <> 'void'
        GROUP BY cu.id
        ORDER BY discount_cents DESC, cu.code
        """,
        {},
    )
    accounts: list[dict[str, Any]] = []
    for row in rows:
        discount = int(row["discount_cents"])
        subtotal = int(row["subtotal_cents"])
        accounts.append(
            {
                "customer": row["customer"],
                "invoices": int(row["invoices"]),
                "discount_cents": discount,
                "discount": format_cents(discount),
                "subtotal_cents": subtotal,
                "subtotal": format_cents(subtotal),
                "discount_share": round(100.0 * discount / subtotal, 1) if subtotal else 0.0,
            }
        )
    total_discount = sum(int(row["discount_cents"]) for row in accounts)
    total_subtotal = sum(int(row["subtotal_cents"]) for row in accounts)
    return {
        "accounts": accounts,
        "count": len(accounts),
        "with_discount": sum(1 for row in accounts if int(row["discount_cents"]) > 0),
        "discount_cents": total_discount,
        "discount": format_cents(total_discount),
        "discount_share": round(100.0 * total_discount / total_subtotal, 1)
        if total_subtotal
        else 0.0,
    }


__all__ = ["invoice_discount_mix"]
