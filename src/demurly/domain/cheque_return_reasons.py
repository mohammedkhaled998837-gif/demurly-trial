"""Why paper came back: the answer the bank wrote on the slip."""

from __future__ import annotations

import json
from typing import Any

from demurly.domain.money import format_cents
from demurly.domain.rollups import by_month
from demurly.store.db import Database
from demurly.store.query import fetch_all


def cheque_return_reasons(db: Database) -> dict[str, Any]:
    """Returned cheques grouped by the reason recorded when they came back.

    One returned cheque is a customer whose account was short that morning; twenty
    returned on the same words is a customer paying with paper that was never going
    to clear, and the report puts the money behind each answer.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT a.id, a.actor, a.detail_json, ch.amount_cents, ch.bank, ch.due_on, ch.settled_on,
               ch.reference, cu.code AS customer_code
        FROM audit_log a
        JOIN cheques ch ON ch.id = CAST(json_extract(a.detail_json, '$.cheque') AS INTEGER)
        JOIN customers cu ON cu.id = ch.customer_id
        WHERE a.action = 'cheque.bounced'
        ORDER BY a.id
        """,
        {},
    )
    returns: list[dict[str, Any]] = []
    for row in rows:
        detail = json.loads(str(row["detail_json"]))
        reason = str(detail.get("reason", "")).strip() or "no reason recorded"
        returns.append(
            {
                "reference": row["reference"],
                "customer": row["customer_code"],
                "bank": row["bank"],
                "due_on": detail.get("due_on", row["due_on"]),
                "returned_on": detail.get("on", row["settled_on"]),
                "reason": reason,
                "recorded_by": row["actor"],
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
            }
        )
    grouped: dict[str, dict[str, Any]] = {}
    for entry in returns:
        key = str(entry["reason"]).strip().lower()
        bucket = grouped.setdefault(
            key,
            {"reason": entry["reason"], "cheques": 0, "cents": 0, "customers": set()},
        )
        bucket["cheques"] = int(bucket["cheques"]) + 1
        bucket["cents"] = int(bucket["cents"]) + int(entry["amount_cents"])
        bucket["customers"].add(str(entry["customer"]))
    reasons = [
        {
            "reason": bucket["reason"],
            "cheques": bucket["cheques"],
            "customers": len(bucket["customers"]),
            "amount": format_cents(int(bucket["cents"])),
            "amount_cents": int(bucket["cents"]),
        }
        for bucket in grouped.values()
    ]
    reasons.sort(key=lambda row: (-int(row["cheques"]), -int(row["amount_cents"])))
    months = by_month(
        returns,
        date_key="returned_on",
        count_key="cheques",
    )
    by_bank: dict[str, dict[str, Any]] = {}
    for entry in returns:
        bucket = by_bank.setdefault(
            str(entry["bank"] or "unspecified"),
            {"bank": str(entry["bank"] or "unspecified"), "cheques": 0, "cents": 0},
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
    total = sum(int(entry["amount_cents"]) for entry in returns)
    return {
        "returns": returns,
        "count": len(returns),
        "amount_cents": total,
        "amount": format_cents(total),
        "reasons": reasons,
        "by_bank": banks,
        "by_month": months,
    }


__all__ = ["cheque_return_reasons"]
