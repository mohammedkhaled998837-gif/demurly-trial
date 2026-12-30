"""Money that came back after the desk had already given the bill up."""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, parse_date
from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def relief_after_write_off(db: Database) -> dict[str, Any]:
    """Credit notes and receipts landing on a bill that was already written off.

    A write-off says the desk does not expect the money. Money that arrives afterwards
    is a recovery and belongs in a different line from the collection it would have
    been, and a credit note raised on a written-off bill relieves the same money twice.
    The report puts both next to the write-off they came after.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT v.number AS invoice_number, cu.code AS customer_code,
               w.written_on, w.amount_cents AS written_cents,
               (SELECT COALESCE(SUM(c.amount_cents), 0) FROM credit_notes c
                WHERE c.invoice_id = v.id AND c.reversed_on IS NULL
                  AND c.issued_on > w.written_on) AS later_credited_cents,
               (SELECT COALESCE(SUM(a.amount_cents), 0) FROM payment_allocations a
                JOIN payments p ON p.id = a.payment_id
                WHERE a.invoice_id = v.id AND p.received_on > w.written_on
                  AND p.id NOT IN (SELECT payment_id FROM payment_reversals))
                   AS later_paid_cents,
               (SELECT MAX(p.received_on) FROM payment_allocations a
                JOIN payments p ON p.id = a.payment_id
                WHERE a.invoice_id = v.id AND p.received_on > w.written_on)
                   AS last_paid_on
        FROM write_offs w
        JOIN invoices v ON v.id = w.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE w.reversed_on IS NULL
        ORDER BY w.written_on DESC, v.number
        """,
        {},
    )
    recoveries: list[dict[str, Any]] = []
    for row in rows:
        credited = int(row["later_credited_cents"] or 0)
        paid = int(row["later_paid_cents"] or 0)
        if credited == 0 and paid == 0:
            continue
        written = parse_date(str(row["written_on"]), field="written_on")
        last_paid = row["last_paid_on"]
        recoveries.append(
            {
                "invoice": row["invoice_number"],
                "customer": row["customer_code"],
                "written_on": row["written_on"],
                "written": format_cents(int(row["written_cents"])),
                "credited_after": format_cents(credited),
                "paid_after": format_cents(paid),
                "recovered_cents": credited + paid,
                "recovered": format_cents(credited + paid),
                "days_to_last_payment": days_between(
                    written, parse_date(str(last_paid), field="last_paid_on")
                )
                if last_paid
                else None,
            }
        )
    recoveries.sort(key=lambda entry: (-int(entry["recovered_cents"]), str(entry["invoice"])))
    by_customer: dict[str, dict[str, Any]] = {}
    for entry in recoveries:
        bucket = by_customer.setdefault(
            str(entry["customer"]), {"customer": str(entry["customer"]), "invoices": 0, "cents": 0}
        )
        bucket["invoices"] = int(bucket["invoices"]) + 1
        bucket["cents"] = int(bucket["cents"]) + int(entry["recovered_cents"])
    customers = [
        {
            "customer": bucket["customer"],
            "invoices": bucket["invoices"],
            "recovered": format_cents(int(bucket["cents"])),
            "recovered_cents": int(bucket["cents"]),
        }
        for bucket in by_customer.values()
    ]
    customers.sort(key=lambda row: -int(row["recovered_cents"]))
    total = sum(int(entry["recovered_cents"]) for entry in recoveries)
    return {
        "recoveries": recoveries,
        "count": len(recoveries),
        "recovered_cents": total,
        "recovered": format_cents(total),
        "by_customer": customers,
    }


__all__ = ["relief_after_write_off"]
