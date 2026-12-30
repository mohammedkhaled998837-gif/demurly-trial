"""The receipts that settled more than one bill."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def shared_payments(db: Database) -> dict[str, Any]:
    """Receipts allocated across more than one invoice, with what each covered.

    A transfer that settles four bills is a customer paying a statement rather than a
    bill, and the desk has to unpick it by hand when one of the four is argued about.
    Reversed receipts are left out, because a withdrawal is not money that settled
    anything.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT p.id, p.reference, p.received_on, cu.code AS customer,
               count(a.invoice_id) AS invoices,
               coalesce(sum(a.amount_cents), 0) AS allocated_cents,
               p.amount_cents
        FROM payments p
        JOIN customers cu ON cu.id = p.customer_id
        JOIN payment_allocations a ON a.payment_id = p.id
        LEFT JOIN payment_reversals r ON r.payment_id = p.id
        WHERE r.id IS NULL
        GROUP BY p.id
        HAVING count(a.invoice_id) > 1
        ORDER BY invoices DESC, p.received_on, p.id
        """,
        {},
    )
    payments: list[dict[str, Any]] = []
    per_customer: dict[str, int] = {}
    for row in rows:
        invoices = int(row["invoices"])
        per_customer[row["customer"]] = per_customer.get(row["customer"], 0) + 1
        payments.append(
            {
                "reference": row["reference"],
                "customer": row["customer"],
                "received_on": row["received_on"],
                "invoices": invoices,
                "amount": format_cents(int(row["amount_cents"])),
                "allocated": format_cents(int(row["allocated_cents"])),
                "unallocated_cents": max(int(row["amount_cents"]) - int(row["allocated_cents"]), 0),
            }
        )
    accounts = sorted(per_customer.items(), key=lambda item: (-item[1], item[0]))
    return {
        "payments": payments,
        "count": len(payments),
        "invoices": sum(int(row["invoices"]) for row in payments),
        "accounts": [{"customer": name, "payments": count} for name, count in accounts],
        "unallocated_cents": sum(int(row["unallocated_cents"]) for row in payments),
    }


__all__ = ["shared_payments"]
