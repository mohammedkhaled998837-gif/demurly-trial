"""The bills that came in more than one payment."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def partial_payers(db: Database) -> dict[str, Any]:
    """Invoices settled by more than one payment, with what each piece was.

    A bill paid in three pieces is a customer paying what they can rather than what
    they owe, and the count of pieces per account says how much of the book is being
    carried that way. Reversed receipts are left out, because a withdrawal is not a
    second payment.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT v.number AS invoice, cu.code AS customer, v.total_cents,
               count(a.id) AS pieces,
               coalesce(sum(a.amount_cents), 0) AS paid_cents
        FROM invoices v
        JOIN customers cu ON cu.id = v.customer_id
        JOIN payment_allocations a ON a.invoice_id = v.id
        JOIN payments p ON p.id = a.payment_id
        LEFT JOIN payment_reversals r ON r.payment_id = p.id
        WHERE v.status <> 'void' AND r.id IS NULL
        GROUP BY v.id
        HAVING count(a.id) > 1
        ORDER BY pieces DESC, v.number
        """,
        {},
    )
    invoices: list[dict[str, Any]] = []
    per_customer: dict[str, int] = {}
    for row in rows:
        pieces = int(row["pieces"])
        per_customer[row["customer"]] = per_customer.get(row["customer"], 0) + 1
        invoices.append(
            {
                "invoice": row["invoice"],
                "customer": row["customer"],
                "pieces": pieces,
                "total": format_cents(int(row["total_cents"])),
                "paid": format_cents(int(row["paid_cents"])),
                "short_cents": max(int(row["total_cents"]) - int(row["paid_cents"]), 0),
                "short": format_cents(max(int(row["total_cents"]) - int(row["paid_cents"]), 0)),
            }
        )
    accounts = sorted(per_customer.items(), key=lambda item: (-item[1], item[0]))
    return {
        "invoices": invoices,
        "count": len(invoices),
        "accounts": [{"customer": name, "invoices": count} for name, count in accounts],
        "pieces": sum(int(row["pieces"]) for row in invoices),
    }


__all__ = ["partial_payers"]
