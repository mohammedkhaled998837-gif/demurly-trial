"""The drawer as it stands today: how much paper, whose, and how concentrated.

A cheque register lists paper. What the desk needs to know before it counts on any
of it is how much of the drawer is one customer's word: three accounts holding most
of the paper is a risk the total hides, and a cheque that has sat past its own date
without being presented is paper that is quietly going stale. This is the drawer as
one position rather than as a list.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def drawer(db: Database, *, as_of: str, customer_code: str | None = None) -> dict[str, Any]:
    """What is in the drawer, when it can be presented, and how concentrated it is.

    A cheque past its due date and still held is counted apart: it is not paper the
    desk can present tomorrow without asking the customer first, and mixing it into
    the week's expectation is how a forecast goes wrong.
    """
    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    rows = fetch_all(
        db.connection,
        """
        SELECT ch.due_on, ch.reference, ch.bank, ch.amount_cents, cu.code AS customer_code
        FROM cheques ch
        JOIN customers cu ON cu.id = ch.customer_id
        WHERE ch.status = 'held'
        """,
        {},
    )
    held = []
    for row in rows:
        code = str(row["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        due_in = days_between(day, parse_date(str(row["due_on"]), field="due_on"))
        held.append(
            {
                "customer": code,
                "reference": row["reference"],
                "bank": row["bank"],
                "due_on": row["due_on"],
                "due_in_days": due_in,
                "overdue": due_in < 0,
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
            }
        )
    total = sum(int(row["amount_cents"]) for row in held)
    by_customer: dict[str, dict[str, Any]] = {}
    for row in held:
        bucket = by_customer.setdefault(
            str(row["customer"]),
            {"customer": str(row["customer"]), "cheques": 0, "amount_cents": 0},
        )
        bucket["cheques"] = int(bucket["cheques"]) + 1
        bucket["amount_cents"] = int(bucket["amount_cents"]) + int(row["amount_cents"])
    customers = [
        {
            "customer": bucket["customer"],
            "cheques": bucket["cheques"],
            "amount_cents": int(bucket["amount_cents"]),
            "amount": format_cents(int(bucket["amount_cents"])),
            "share": round(100.0 * int(bucket["amount_cents"]) / total, 1) if total else 0.0,
        }
        for bucket in by_customer.values()
    ]
    customers.sort(key=lambda row: -int(row["amount_cents"]))
    top_share = round(sum(float(row["share"]) for row in customers[:3]), 1)
    by_bank: dict[str, dict[str, Any]] = {}
    for row in held:
        bank = str(row["bank"] or "").strip() or "bank not recorded"
        bucket = by_bank.setdefault(bank, {"bank": bank, "cheques": 0, "amount_cents": 0})
        bucket["cheques"] = int(bucket["cheques"]) + 1
        bucket["amount_cents"] = int(bucket["amount_cents"]) + int(row["amount_cents"])
    banks = [
        {
            "bank": bucket["bank"],
            "cheques": bucket["cheques"],
            "amount_cents": int(bucket["amount_cents"]),
            "amount": format_cents(int(bucket["amount_cents"])),
            "share": round(100.0 * int(bucket["amount_cents"]) / total, 1) if total else 0.0,
        }
        for bucket in by_bank.values()
    ]
    banks.sort(key=lambda row: -int(row["amount_cents"]))
    by_month: dict[str, dict[str, Any]] = {}
    for row in held:
        month = str(row["due_on"])[:7]
        bucket = by_month.setdefault(month, {"month": month, "cheques": 0, "amount_cents": 0})
        bucket["cheques"] = int(bucket["cheques"]) + 1
        bucket["amount_cents"] = int(bucket["amount_cents"]) + int(row["amount_cents"])
    months = [
        {
            "month": bucket["month"],
            "cheques": bucket["cheques"],
            "amount_cents": int(bucket["amount_cents"]),
            "amount": format_cents(int(bucket["amount_cents"])),
        }
        for bucket in sorted(by_month.values(), key=lambda item: str(item["month"]))
    ]
    return {
        "as_of": format_date(day),
        "customer": wanted,
        "cheques": held,
        "count": len(held),
        "total_cents": total,
        "total": format_cents(total),
        "due_this_week_cents": sum(
            int(row["amount_cents"]) for row in held if 0 <= int(row["due_in_days"]) <= 7
        ),
        "due_this_week": format_cents(
            sum(int(row["amount_cents"]) for row in held if 0 <= int(row["due_in_days"]) <= 7)
        ),
        "overdue": [row for row in held if row["overdue"]],
        "overdue_cents": sum(int(row["amount_cents"]) for row in held if row["overdue"]),
        "by_customer": customers,
        "by_bank": banks,
        "by_month": months,
        "top_three_share": top_share,
        "concentrated": top_share >= 60.0 and len(customers) > 1,
    }


__all__ = ["drawer"]
