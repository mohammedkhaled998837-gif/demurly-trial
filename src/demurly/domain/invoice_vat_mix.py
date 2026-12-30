"""How much of each month's billing is tax the desk only passes on."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def invoice_vat_mix(db: Database, *, months: int = 6) -> dict[str, Any]:
    """Billed money per month split into the charge and the tax on it.

    The tax is not the desk's money and never was, so a month whose billing looks strong
    because a customer moved into the standard rate is a month the desk should read
    twice. Only the last few months are shown, because a running total of every bill
    ever raised says nothing about the quarter being managed.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT substr(issued_on, 1, 7) AS month,
               count(*) AS invoices,
               coalesce(sum(subtotal_cents), 0) AS subtotal_cents,
               coalesce(sum(discount_cents), 0) AS discount_cents,
               coalesce(sum(total_cents), 0) AS total_cents
        FROM invoices
        WHERE status <> 'void'
        GROUP BY month
        ORDER BY month DESC
        """,
        {},
    )
    kept = rows[: max(months, 1)]
    months_out: list[dict[str, Any]] = []
    for row in kept:
        subtotal = int(row["subtotal_cents"])
        discount = int(row["discount_cents"])
        total = int(row["total_cents"])
        net = subtotal - discount
        tax = max(total - net, 0)
        months_out.append(
            {
                "month": row["month"],
                "invoices": int(row["invoices"]),
                "net_cents": net,
                "net": format_cents(net),
                "tax_cents": tax,
                "tax": format_cents(tax),
                "total": format_cents(total),
                "tax_share": round(100.0 * tax / total, 1) if total else 0.0,
            }
        )
    net_total = sum(int(row["net_cents"]) for row in months_out)
    tax_total = sum(int(row["tax_cents"]) for row in months_out)
    billed = net_total + tax_total
    return {
        "months": months_out,
        "count": len(months_out),
        "net_cents": net_total,
        "net": format_cents(net_total),
        "tax_cents": tax_total,
        "tax": format_cents(tax_total),
        "total": format_cents(billed),
        "tax_share": round(100.0 * tax_total / billed, 1) if billed else 0.0,
    }


__all__ = ["invoice_vat_mix"]
