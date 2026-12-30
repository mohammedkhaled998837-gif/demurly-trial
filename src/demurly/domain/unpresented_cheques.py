"""Cheques that fell due and nobody took to the bank."""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def unpresented_cheques(db: Database, *, as_of: str, grace_days: int = 0) -> dict[str, Any]:
    """Held cheques whose due day has passed by more than the grace given.

    A cheque in the drawer on its date is a bank run waiting to happen; the same one a
    month later is paper the customer has already funded and the desk has not
    collected. The report counts the days past the date, because that is the money the
    desk is sitting on rather than waiting for.
    """
    day = parse_date(as_of, field="as_of")
    rows = fetch_all(
        db.connection,
        """
        SELECT ch.id, ch.reference, ch.bank, ch.due_on, ch.amount_cents, ch.received_on,
               cu.code AS customer_code
        FROM cheques ch
        JOIN customers cu ON cu.id = ch.customer_id
        WHERE ch.status = 'held'
        ORDER BY ch.due_on, ch.id
        """,
        {},
    )
    late: list[dict[str, Any]] = []
    for row in rows:
        due = parse_date(str(row["due_on"]), field="due_on")
        past = days_between(due, day)
        if past <= grace_days:
            continue
        late.append(
            {
                "cheque": int(row["id"]),
                "reference": row["reference"],
                "bank": str(row["bank"] or "unspecified"),
                "customer": row["customer_code"],
                "received_on": row["received_on"],
                "due_on": row["due_on"],
                "days_past": past,
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
            }
        )
    late.sort(key=lambda entry: (-int(entry["days_past"]), -int(entry["amount_cents"])))
    by_bank: dict[str, dict[str, Any]] = {}
    for entry in late:
        bucket = by_bank.setdefault(
            str(entry["bank"]), {"bank": str(entry["bank"]), "cheques": 0, "cents": 0}
        )
        bucket["cheques"] = int(bucket["cheques"]) + 1
        bucket["cents"] = int(bucket["cents"]) + int(entry["amount_cents"])
    banks = [
        {
            "bank": bucket["bank"],
            "cheques": bucket["cheques"],
            "amount": format_cents(int(bucket["cents"])),
            "amount_cents": int(bucket["cents"]),
        }
        for bucket in by_bank.values()
    ]
    banks.sort(key=lambda row: -int(row["amount_cents"]))
    total = sum(int(entry["amount_cents"]) for entry in late)
    return {
        "as_of": format_date(day),
        "grace_days": grace_days,
        "cheques": late,
        "count": len(late),
        "amount_cents": total,
        "amount": format_cents(total),
        "oldest_days": max((int(entry["days_past"]) for entry in late), default=0),
        "by_bank": banks,
    }


__all__ = ["unpresented_cheques"]
