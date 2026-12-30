"""How long the drawer takes to turn paper into money."""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, parse_date
from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def cheque_clearing(db: Database) -> dict[str, Any]:
    """Cleared cheques by the days between the day they fell due and the day they paid.

    A cheque presented on its date clears in a few days; one presented a fortnight
    late is money the desk waited for without saying so. The report measures both
    waits, per bank, because a bank that clears in two days and one that takes a
    week change when the desk can promise the money.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT ch.id, ch.reference, ch.bank, ch.due_on, ch.settled_on, ch.amount_cents,
               cu.code AS customer_code
        FROM cheques ch
        JOIN customers cu ON cu.id = ch.customer_id
        WHERE ch.status = 'cleared' AND ch.settled_on IS NOT NULL
        ORDER BY ch.settled_on DESC, ch.id DESC
        """,
        {},
    )
    cleared: list[dict[str, Any]] = []
    for row in rows:
        due = parse_date(str(row["due_on"]), field="due_on")
        settled = parse_date(str(row["settled_on"]), field="settled_on")
        cleared.append(
            {
                "cheque": int(row["id"]),
                "reference": row["reference"],
                "bank": str(row["bank"] or "unspecified"),
                "customer": row["customer_code"],
                "due_on": row["due_on"],
                "cleared_on": row["settled_on"],
                "days": days_between(due, settled),
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
            }
        )
    by_bank: dict[str, dict[str, Any]] = {}
    for entry in cleared:
        bucket = by_bank.setdefault(
            str(entry["bank"]), {"bank": str(entry["bank"]), "cheques": 0, "days": 0, "cents": 0}
        )
        bucket["cheques"] = int(bucket["cheques"]) + 1
        bucket["days"] = int(bucket["days"]) + int(entry["days"])
        bucket["cents"] = int(bucket["cents"]) + int(entry["amount_cents"])
    banks = [
        {
            "bank": bucket["bank"],
            "cheques": bucket["cheques"],
            "average_days": round(int(bucket["days"]) / int(bucket["cheques"]), 1)
            if int(bucket["cheques"])
            else 0.0,
            "amount": format_cents(int(bucket["cents"])),
            "amount_cents": int(bucket["cents"]),
        }
        for bucket in by_bank.values()
    ]
    banks.sort(key=lambda row: (-float(row["average_days"]), str(row["bank"])))
    total_days = sum(int(entry["days"]) for entry in cleared)
    total = sum(int(entry["amount_cents"]) for entry in cleared)
    return {
        "cheques": cleared,
        "count": len(cleared),
        "average_days": round(total_days / len(cleared), 1) if cleared else 0.0,
        "amount_cents": total,
        "amount": format_cents(total),
        "by_bank": banks,
    }


__all__ = ["cheque_clearing"]
