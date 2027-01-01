"""Invoices raised against an account that was on stop."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def hold_billing(db: Database) -> dict[str, Any]:
    """Every invoice issued while its account was stopped.

    A credit hold is the desk saying it will not carry more money for a customer, and
    an invoice raised during one is either a hold nobody told the billing clerk about
    or a hold that had already been lifted on a handshake. Either way the two records
    disagree, and the report shows the invoice next to the hold it broke.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT v.number AS invoice_number, v.issued_on, v.total_cents, v.status,
               cu.code AS customer_code,
               h.placed_on, h.released_on, h.reason AS hold_reason, h.placed_by
        FROM invoices v
        JOIN customers cu ON cu.id = v.customer_id
        JOIN credit_holds h ON h.customer_id = cu.id
        WHERE (v.status <> 'void' OR v.voided_on>v.issued_on) AND v.corrects IS NULL
          AND v.issued_on >= h.placed_on
          AND (h.released_on IS NULL OR v.issued_on < h.released_on)
        ORDER BY v.issued_on DESC, v.number
        """,
        {},
    )
    breaches: list[dict[str, Any]] = []
    for row in rows:
        breaches.append(
            {
                "invoice": row["invoice_number"],
                "customer": row["customer_code"],
                "issued_on": row["issued_on"],
                "status": row["status"],
                "amount_cents": int(row["total_cents"]),
                "amount": format_cents(int(row["total_cents"])),
                "held_from": row["placed_on"],
                "held_to": row["released_on"],
                "hold_reason": str(row["hold_reason"]).strip() or "no reason recorded",
                "placed_by": row["placed_by"],
                "still_held": row["released_on"] is None,
            }
        )
    by_customer: dict[str, dict[str, Any]] = {}
    for entry in breaches:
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
    customers.sort(key=lambda row: -int(row["amount_cents"]))
    total = sum(int(entry["amount_cents"]) for entry in breaches)
    return {
        "breaches": breaches,
        "count": len(breaches),
        "amount_cents": total,
        "amount": format_cents(total),
        "still_held": sum(1 for entry in breaches if entry["still_held"]),
        "by_customer": customers,
    }


__all__ = ["hold_billing"]
