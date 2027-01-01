"""Invoices whose due day does not match the terms on the account."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def terms_mismatch(db: Database) -> dict[str, Any]:
    """Live invoices whose due day is not the issue day plus the agreed terms.

    The terms are what the desk promised a customer, and the due day on each bill is
    how that promise reached the ledger. A bill due earlier than the terms say is a
    customer chased for money he does not owe yet; one due later is money the desk
    waits for without saying so.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT v.number AS invoice_number, v.issued_on, v.due_on, v.total_cents, v.status,
               cu.code AS customer_code, v.terms_days AS payment_terms_days
        FROM invoices v
        JOIN customers cu ON cu.id = v.customer_id
        WHERE v.status <> 'void' AND v.terms_days > 0
        ORDER BY v.issued_on DESC, v.number
        """,
        {},
    )
    mismatched: list[dict[str, Any]] = []
    for row in rows:
        issued = date.fromisoformat(str(row["issued_on"]))
        expected = issued + timedelta(days=int(row["payment_terms_days"]))
        due = date.fromisoformat(str(row["due_on"]))
        gap = (due - expected).days
        if gap == 0:
            continue
        mismatched.append(
            {
                "invoice": row["invoice_number"],
                "customer": row["customer_code"],
                "issued_on": row["issued_on"],
                "due_on": row["due_on"],
                "expected_due_on": expected.isoformat(),
                "terms_days": int(row["payment_terms_days"]),
                "gap_days": gap,
                "direction": "later" if gap > 0 else "earlier",
                "amount_cents": int(row["total_cents"]),
                "amount": format_cents(int(row["total_cents"])),
            }
        )
    mismatched.sort(key=lambda entry: (-abs(int(entry["gap_days"])), str(entry["invoice"])))
    by_customer: dict[str, dict[str, Any]] = {}
    for entry in mismatched:
        bucket = by_customer.setdefault(
            str(entry["customer"]),
            {"customer": str(entry["customer"]), "invoices": 0, "cents": 0},
        )
        bucket["invoices"] = int(bucket["invoices"]) + 1
        bucket["cents"] = int(bucket["cents"]) + int(entry["amount_cents"])
    customers = [
        {
            "customer": bucket["customer"],
            "invoices": bucket["invoices"],
            "amount": format_cents(int(bucket["cents"])),
            "amount_cents": int(bucket["cents"]),
        }
        for bucket in by_customer.values()
    ]
    customers.sort(key=lambda row: (-int(row["invoices"]), str(row["customer"])))
    return {
        "invoices": mismatched,
        "count": len(mismatched),
        "earlier": sum(1 for entry in mismatched if entry["direction"] == "earlier"),
        "later": sum(1 for entry in mismatched if entry["direction"] == "later"),
        "by_customer": customers,
    }


__all__ = ["terms_mismatch"]
