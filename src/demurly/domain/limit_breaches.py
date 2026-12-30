"""Invoices that pushed an account past the limit it was given."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def limit_breaches(db: Database) -> dict[str, Any]:
    """Each invoice that took an account past its limit on the day it went out.

    The limit is a decision the desk made about how much money it will carry for a
    customer, and an invoice that breaks it is a decision somebody took without
    noticing. The balance is counted as it stood on the issue day, because an
    invoice that is inside the limit today may have been outside it then.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT v.id, v.number, v.issued_on, v.total_cents,
               cu.code AS customer_code, cu.name AS customer_name, cu.credit_limit_cents,
               COALESCE((SELECT SUM(a.amount_cents) FROM payment_allocations a
                         JOIN payments p ON p.id = a.payment_id
                         WHERE a.invoice_id = v.id AND p.received_on <= v.issued_on
                           AND p.id NOT IN (SELECT payment_id FROM payment_reversals)), 0)
                   AS paid_at_issue,
               COALESCE((SELECT SUM(c.amount_cents) FROM credit_notes c
                         WHERE c.invoice_id = v.id AND c.reversed_on IS NULL
                           AND c.issued_on <= v.issued_on), 0) AS credited_at_issue,
               COALESCE((SELECT SUM(w.amount_cents) FROM write_offs w
                         WHERE w.invoice_id = v.id AND w.reversed_on IS NULL
                           AND w.written_on <= v.issued_on), 0) AS written_off_at_issue
        FROM invoices v
        JOIN customers cu ON cu.id = v.customer_id
        WHERE v.status <> 'void'
        ORDER BY cu.code, v.issued_on, v.id
        """,
        {},
    )
    running: dict[str, int] = {}
    breaches: list[dict[str, Any]] = []
    for row in rows:
        code = str(row["customer_code"])
        limit = int(row["credit_limit_cents"])
        balance = running.get(code, 0) + (
            int(row["total_cents"])
            - int(row["paid_at_issue"])
            - int(row["credited_at_issue"])
            - int(row["written_off_at_issue"])
        )
        running[code] = balance
        if limit <= 0 or balance <= limit:
            continue
        breaches.append(
            {
                "customer": code,
                "name": row["customer_name"],
                "invoice": row["number"],
                "issued_on": row["issued_on"],
                "invoice_cents": int(row["total_cents"]),
                "invoice_amount": format_cents(int(row["total_cents"])),
                "limit_cents": limit,
                "limit": format_cents(limit),
                "balance_cents": balance,
                "balance": format_cents(balance),
                "over_cents": balance - limit,
                "over": format_cents(balance - limit),
                "over_share": round(100.0 * (balance - limit) / limit, 1) if limit else 0.0,
            }
        )
    breaches.sort(key=lambda row: (-int(row["over_cents"]), str(row["customer"])))
    by_customer: dict[str, dict[str, Any]] = {}
    for entry in breaches:
        bucket = by_customer.setdefault(
            str(entry["customer"]),
            {"customer": str(entry["customer"]), "breaches": 0, "worst_over_cents": 0},
        )
        bucket["breaches"] = int(bucket["breaches"]) + 1
        bucket["worst_over_cents"] = max(int(bucket["worst_over_cents"]), int(entry["over_cents"]))
    customers = [
        {
            "customer": bucket["customer"],
            "breaches": bucket["breaches"],
            "worst_over": format_cents(int(bucket["worst_over_cents"])),
            "worst_over_cents": int(bucket["worst_over_cents"]),
        }
        for bucket in by_customer.values()
    ]
    customers.sort(key=lambda row: -int(row["worst_over_cents"]))
    return {
        "breaches": breaches,
        "count": len(breaches),
        "customers": customers,
        "worst_over_cents": max((int(entry["over_cents"]) for entry in breaches), default=0),
        "worst_over": format_cents(
            max((int(entry["over_cents"]) for entry in breaches), default=0)
        ),
    }


__all__ = ["limit_breaches"]
