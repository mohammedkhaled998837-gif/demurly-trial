"""Agreed plans whose parts do not cover the invoice they were made for."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def plan_shortfall(db: Database) -> dict[str, Any]:
    """Plans where the parts add up to less than the bill they are against.

    A plan is a promise about the whole invoice, so parts that add up to less leave a
    balance nobody agreed to pay and no part that carries it. The report names the
    gap on each plan, because it is money the desk thinks it has agreed and has not.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT p.id AS plan_id, p.created_on, p.cancelled_on,
               v.number AS invoice_number, v.total_cents, v.status AS invoice_status,
               cu.code AS customer_code,
               (SELECT COALESCE(SUM(i.amount_cents), 0) FROM instalments i
                WHERE i.plan_id = p.id) AS parts_cents,
               (SELECT count(*) FROM instalments i WHERE i.plan_id = p.id) AS parts
        FROM instalment_plans p
        JOIN invoices v ON v.id = p.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE v.status <> 'void'
        ORDER BY p.created_on DESC, p.id DESC
        """,
        {},
    )
    short: list[dict[str, Any]] = []
    for row in rows:
        total = int(row["total_cents"])
        parts = int(row["parts_cents"])
        gap = total - parts
        if gap <= 0:
            continue
        short.append(
            {
                "plan": int(row["plan_id"]),
                "customer": row["customer_code"],
                "invoice": row["invoice_number"],
                "created_on": row["created_on"],
                "status": "cancelled" if row["cancelled_on"] else "open",
                "parts": int(row["parts"]),
                "invoice_cents": total,
                "invoice_amount": format_cents(total),
                "parts_amount": format_cents(parts),
                "gap_cents": gap,
                "gap": format_cents(gap),
                "gap_share": round(100.0 * gap / total, 1) if total else 0.0,
            }
        )
    short.sort(key=lambda entry: (-int(entry["gap_cents"]), str(entry["invoice"])))
    by_customer: dict[str, dict[str, Any]] = {}
    for entry in short:
        bucket = by_customer.setdefault(
            str(entry["customer"]), {"customer": str(entry["customer"]), "plans": 0, "cents": 0}
        )
        bucket["plans"] = int(bucket["plans"]) + 1
        bucket["cents"] = int(bucket["cents"]) + int(entry["gap_cents"])
    customers = [
        {
            "customer": bucket["customer"],
            "plans": bucket["plans"],
            "gap": format_cents(int(bucket["cents"])),
            "gap_cents": int(bucket["cents"]),
        }
        for bucket in by_customer.values()
    ]
    customers.sort(key=lambda row: -int(row["gap_cents"]))
    total_gap = sum(int(entry["gap_cents"]) for entry in short)
    return {
        "plans": short,
        "count": len(short),
        "gap_cents": total_gap,
        "gap": format_cents(total_gap),
        "by_customer": customers,
    }


__all__ = ["plan_shortfall"]
