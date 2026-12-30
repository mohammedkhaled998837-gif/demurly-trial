"""Credit notes by the reason written on them: what the desk keeps giving back."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.domain.rollups import by_month
from demurly.store.db import Database
from demurly.store.query import fetch_all


def credit_note_reasons(db: Database) -> dict[str, Any]:
    """The credit notes the desk issued, grouped by the reason on the note.

    A credit note is money the desk decided not to collect, and the reason is the
    only record of why. Grouped, the sentences say whether the desk is giving money
    back for its own mistakes or for the customer's convenience, and the reversed
    ones are left out because a reversed note was never really given.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT c.id, c.issued_on, c.amount_cents, c.reason, c.created_by,
               v.number AS invoice_number, cu.code AS customer_code
        FROM credit_notes c
        JOIN invoices v ON v.id = c.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE c.reversed_on IS NULL
        ORDER BY c.issued_on, c.id
        """,
        {},
    )
    notes: list[dict[str, Any]] = []
    for row in rows:
        notes.append(
            {
                "note": int(row["id"]),
                "invoice": row["invoice_number"],
                "customer": row["customer_code"],
                "issued_on": row["issued_on"],
                "reason": str(row["reason"]).strip() or "no reason recorded",
                "issued_by": row["created_by"],
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
            }
        )
    grouped: dict[str, dict[str, Any]] = {}
    for entry in notes:
        key = str(entry["reason"]).strip().lower()
        bucket = grouped.setdefault(
            key,
            {"reason": entry["reason"], "notes": 0, "cents": 0, "customers": set()},
        )
        bucket["notes"] = int(bucket["notes"]) + 1
        bucket["cents"] = int(bucket["cents"]) + int(entry["amount_cents"])
        bucket["customers"].add(str(entry["customer"]))
    reasons = [
        {
            "reason": bucket["reason"],
            "notes": bucket["notes"],
            "customers": len(bucket["customers"]),
            "amount": format_cents(int(bucket["cents"])),
            "amount_cents": int(bucket["cents"]),
        }
        for bucket in grouped.values()
    ]
    reasons.sort(key=lambda row: (-int(row["amount_cents"]), -int(row["notes"])))
    months = by_month(
        notes,
        date_key="issued_on",
        count_key="notes",
    )
    by_actor: dict[str, dict[str, Any]] = {}
    for entry in notes:
        who = str(entry["issued_by"] or "not recorded")
        bucket = by_actor.setdefault(who, {"issued_by": who, "notes": 0, "cents": 0})
        bucket["notes"] = int(bucket["notes"]) + 1
        bucket["cents"] = int(bucket["cents"]) + int(entry["amount_cents"])
    actors = [
        {
            "issued_by": bucket["issued_by"],
            "notes": bucket["notes"],
            "amount": format_cents(int(bucket["cents"])),
            "amount_cents": int(bucket["cents"]),
        }
        for bucket in by_actor.values()
    ]
    actors.sort(key=lambda row: -int(row["amount_cents"]))
    total = sum(int(entry["amount_cents"]) for entry in notes)
    return {
        "notes": notes,
        "count": len(notes),
        "amount_cents": total,
        "amount": format_cents(total),
        "reasons": reasons,
        "by_actor": actors,
        "by_month": months,
    }


__all__ = ["credit_note_reasons"]
