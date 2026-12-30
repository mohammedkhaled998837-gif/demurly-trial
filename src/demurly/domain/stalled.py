"""Invoices that took some money and then stopped.

A part-paid invoice is the most deceptive row in an ageing report: it is not
overdue enough to chase and not paid enough to ignore, and it sits in the middle of
the book for months. What makes it stalled is not the balance but the silence: the
last payment was long enough ago that the customer has stopped treating it as a
live conversation. The report names those, with the day the money last moved, so
the desk can decide whether to chase, to plan or to give it up.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def stalled_invoices(
    db: Database,
    *,
    as_of: str,
    quiet_days: int = 60,
    customer_code: str | None = None,
    min_amount_cents: int = 0,
) -> dict[str, Any]:
    """Part-paid invoices with nothing paid against them for a while.

    The silence is measured from the later of the last payment and the issue date,
    because an invoice nobody has ever paid is a different problem with its own
    report, and mixing the two hides both.
    """
    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    rows = fetch_all(
        db.connection,
        """
        SELECT v.number, v.issued_on, v.due_on, v.total_cents, v.status,
               cu.code AS customer_code,
               cu.segment AS segment,
               COALESCE((SELECT SUM(a.amount_cents) FROM payment_allocations a
                         WHERE a.invoice_id = v.id
                           AND a.payment_id NOT IN (SELECT payment_id FROM payment_reversals)), 0)
                   AS paid_cents,
               COALESCE((SELECT SUM(c.amount_cents) FROM credit_notes c
                         WHERE c.invoice_id = v.id AND c.reversed_on IS NULL), 0)
                   AS credited_cents,
               COALESCE((SELECT SUM(w.amount_cents) FROM write_offs w
                         WHERE w.invoice_id = v.id AND w.reversed_on IS NULL), 0)
                   AS written_off_cents,
               (SELECT MAX(p.received_on) FROM payment_allocations a
                  JOIN payments p ON p.id = a.payment_id
                 WHERE a.invoice_id = v.id
                   AND a.payment_id NOT IN (SELECT payment_id FROM payment_reversals))
                   AS last_paid_on
        FROM invoices v
        JOIN customers cu ON cu.id = v.customer_id
        WHERE v.status IN ('issued', 'partially_paid')
        ORDER BY v.due_on, v.number
        """,
        {},
    )
    invoices: list[dict[str, Any]] = []
    for row in rows:
        code = str(row["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        paid = int(row["paid_cents"])
        if paid <= 0:
            continue
        owed = (
            int(row["total_cents"])
            - paid
            - int(row["credited_cents"])
            - int(row["written_off_cents"])
        )
        if owed <= 0 or owed < min_amount_cents:
            continue
        last_paid = row["last_paid_on"]
        quiet_from = str(last_paid) if last_paid else str(row["issued_on"])
        quiet = days_between(parse_date(quiet_from, field="quiet_from"), day)
        if quiet < quiet_days:
            continue
        invoices.append(
            {
                "invoice": row["number"],
                "customer": code,
                "segment": row["segment"],
                "issued_on": row["issued_on"],
                "due_on": row["due_on"],
                "total": format_cents(int(row["total_cents"])),
                "paid": format_cents(paid),
                "owed_cents": owed,
                "owed": format_cents(owed),
                "last_paid_on": last_paid,
                "quiet_days": quiet,
                "paid_share": round(100.0 * paid / int(row["total_cents"]), 1)
                if int(row["total_cents"])
                else 0.0,
            }
        )
    invoices.sort(key=lambda row: (-int(row["quiet_days"]), -int(row["owed_cents"])))
    by_customer: dict[str, dict[str, Any]] = {}
    for invoice in invoices:
        bucket = by_customer.setdefault(
            str(invoice["customer"]),
            {"customer": str(invoice["customer"]), "invoices": 0, "owed_cents": 0, "quiet_days": 0},
        )
        bucket["invoices"] = int(bucket["invoices"]) + 1
        bucket["owed_cents"] = int(bucket["owed_cents"]) + int(invoice["owed_cents"])
        bucket["quiet_days"] = max(int(bucket["quiet_days"]), int(invoice["quiet_days"]))
    customers = [
        {
            "customer": bucket["customer"],
            "invoices": bucket["invoices"],
            "owed": format_cents(int(bucket["owed_cents"])),
            "owed_cents": int(bucket["owed_cents"]),
            "quiet_days": bucket["quiet_days"],
        }
        for bucket in by_customer.values()
    ]
    customers.sort(key=lambda row: (-int(row["owed_cents"]), str(row["customer"])))
    by_month: dict[str, dict[str, Any]] = {}
    for invoice in invoices:
        month = str(invoice["issued_on"])[:7]
        bucket = by_month.setdefault(month, {"month": month, "invoices": 0, "owed_cents": 0})
        bucket["invoices"] = int(bucket["invoices"]) + 1
        bucket["owed_cents"] = int(bucket["owed_cents"]) + int(invoice["owed_cents"])
    months = [
        {
            "month": bucket["month"],
            "invoices": bucket["invoices"],
            "owed": format_cents(int(bucket["owed_cents"])),
            "owed_cents": int(bucket["owed_cents"]),
        }
        for bucket in sorted(by_month.values(), key=lambda item: str(item["month"]))
    ]
    by_segment: dict[str, dict[str, Any]] = {}
    for invoice in invoices:
        segment = str(invoice["segment"] or "unassigned")
        bucket = by_segment.setdefault(
            segment, {"segment": segment, "invoices": 0, "owed_cents": 0, "quiet_days": 0}
        )
        bucket["invoices"] = int(bucket["invoices"]) + 1
        bucket["owed_cents"] = int(bucket["owed_cents"]) + int(invoice["owed_cents"])
        bucket["quiet_days"] = max(int(bucket["quiet_days"]), int(invoice["quiet_days"]))
    segments = [
        {
            "segment": bucket["segment"],
            "invoices": bucket["invoices"],
            "owed": format_cents(int(bucket["owed_cents"])),
            "owed_cents": int(bucket["owed_cents"]),
            "quiet_days": bucket["quiet_days"],
        }
        for bucket in sorted(by_segment.values(), key=lambda item: -int(item["owed_cents"]))
    ]
    return {
        "as_of": format_date(day),
        "quiet_days": quiet_days,
        "customer": wanted,
        "invoices": invoices,
        "count": len(invoices),
        "owed_cents": sum(int(row["owed_cents"]) for row in invoices),
        "owed": format_cents(sum(int(row["owed_cents"]) for row in invoices)),
        "by_customer": customers,
        "by_month": months,
        "by_segment": segments,
    }


__all__ = ["stalled_invoices"]
