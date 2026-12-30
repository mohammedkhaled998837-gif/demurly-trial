"""Whether the parts of an agreed plan arrive on the day they were agreed for.

A plan that is kept is the difference between a customer and a write-off, and
"kept" is not a feeling: every part has a day it was agreed for and a day it was
paid on, and the gap between them is the only honest measure of whether the
agreement is working. A customer whose parts arrive nine days late every month is
still paying, and the desk should keep the plan and stop believing the dates. One
who pays the first two and then stops is a different conversation.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def plan_slippage(
    db: Database,
    *,
    as_of: str,
    customer_code: str | None = None,
) -> dict[str, Any]:
    """Paid parts by how late they arrived, and what is still late today.

    A part paid on its due day is on time; the average is over the paid parts only,
    because a part that has not arrived has no delay yet, only an age. The unpaid
    ones are reported next to it as what is late today, so the two measures never
    get added into one number that means neither.
    """
    day = parse_date(as_of, field="as_of")
    rows = fetch_all(
        db.connection,
        """
        SELECT i.id, i.due_on, i.settled_on, i.amount_cents, p.id AS plan_id,
               v.number AS invoice_number, cu.code AS customer_code,
               p.cancelled_on
        FROM instalments i
        JOIN instalment_plans p ON p.id = i.plan_id
        JOIN invoices v ON v.id = p.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        ORDER BY i.due_on, i.id
        """,
        {},
    )
    wanted = None if customer_code is None else customer_code.strip().upper()
    parts: list[dict[str, Any]] = []
    for row in rows:
        code = str(row["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        due = parse_date(str(row["due_on"]), field="due_on")
        settled = row["settled_on"]
        if settled is not None:
            late = days_between(due, parse_date(str(settled), field="settled_on"))
            parts.append(
                {
                    "plan": int(row["plan_id"]),
                    "invoice": row["invoice_number"],
                    "customer": code,
                    "due_on": row["due_on"],
                    "settled_on": settled,
                    "days_late": late,
                    "on_time": late <= 0,
                    "amount": format_cents(int(row["amount_cents"])),
                    "amount_cents": int(row["amount_cents"]),
                    "state": "paid",
                }
            )
            continue
        age = days_between(due, day)
        parts.append(
            {
                "plan": int(row["plan_id"]),
                "invoice": row["invoice_number"],
                "customer": code,
                "due_on": row["due_on"],
                "settled_on": None,
                "days_late": max(0, age),
                "on_time": None,
                "amount": format_cents(int(row["amount_cents"])),
                "amount_cents": int(row["amount_cents"]),
                "state": "cancelled" if row["cancelled_on"] else ("late" if age > 0 else "due"),
            }
        )
    paid = [part for part in parts if part["state"] == "paid"]
    late_today = [part for part in parts if part["state"] == "late"]
    by_month: dict[str, dict[str, Any]] = {}
    for part in parts:
        month = str(part["due_on"])[:7]
        bucket = by_month.setdefault(
            month, {"month": month, "parts": 0, "paid": 0, "on_time": 0, "late_today": 0}
        )
        bucket["parts"] = int(bucket["parts"]) + 1
        if part["state"] == "paid":
            bucket["paid"] = int(bucket["paid"]) + 1
            if part["on_time"]:
                bucket["on_time"] = int(bucket["on_time"]) + 1
        elif part["state"] == "late":
            bucket["late_today"] = int(bucket["late_today"]) + 1
    months = [
        {
            "month": bucket["month"],
            "parts": bucket["parts"],
            "paid": bucket["paid"],
            "on_time": bucket["on_time"],
            "on_time_share": round(100.0 * int(bucket["on_time"]) / int(bucket["paid"]), 1)
            if int(bucket["paid"])
            else 0.0,
            "late_today": bucket["late_today"],
        }
        for bucket in sorted(by_month.values(), key=lambda item: str(item["month"]))
    ]
    by_customer = _roll(parts, "customer")
    return {
        "as_of": format_date(day),
        "customer": wanted,
        "parts": parts,
        "count": len(parts),
        "paid": len(paid),
        "on_time": sum(1 for part in paid if part["on_time"]),
        "on_time_share": round(100.0 * sum(1 for part in paid if part["on_time"]) / len(paid), 1)
        if paid
        else 0.0,
        "average_late_days": round(sum(int(part["days_late"]) for part in paid) / len(paid), 1)
        if paid
        else 0.0,
        "late_today": len(late_today),
        "late_today_cents": sum(int(part["amount_cents"]) for part in late_today),
        "late_today_amount": format_cents(sum(int(part["amount_cents"]) for part in late_today)),
        "by_customer": by_customer,
        "by_month": months,
    }


def _roll(parts: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    """On-time share and average delay grouped by one column of the part."""
    buckets: dict[str, dict[str, Any]] = {}
    for part in parts:
        bucket = buckets.setdefault(
            str(part[key]),
            {
                key: str(part[key]),
                "parts": 0,
                "paid": 0,
                "on_time": 0,
                "late_days": 0,
                "late_today_cents": 0,
            },
        )
        bucket["parts"] = int(bucket["parts"]) + 1
        if part["state"] == "paid":
            bucket["paid"] = int(bucket["paid"]) + 1
            bucket["late_days"] = int(bucket["late_days"]) + int(part["days_late"])
            if part["on_time"]:
                bucket["on_time"] = int(bucket["on_time"]) + 1
        elif part["state"] == "late":
            bucket["late_today_cents"] = int(bucket["late_today_cents"]) + int(part["amount_cents"])
    rows = [
        {
            key: bucket[key],
            "parts": bucket["parts"],
            "paid": bucket["paid"],
            "on_time_share": round(100.0 * int(bucket["on_time"]) / int(bucket["paid"]), 1)
            if int(bucket["paid"])
            else 0.0,
            "average_late_days": round(int(bucket["late_days"]) / int(bucket["paid"]), 1)
            if int(bucket["paid"])
            else 0.0,
            "late_today": format_cents(int(bucket["late_today_cents"])),
        }
        for bucket in buckets.values()
    ]
    rows.sort(key=lambda row: (float(row["on_time_share"]), -float(row["average_late_days"])))
    return rows


__all__ = ["plan_slippage"]
