"""Paper that came back and went in again: whose cheque the bank refused twice."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.domain.rollups import by_month
from demurly.store.db import Database
from demurly.store.query import fetch_all


def cheque_redeposits(db: Database, *, min_redeposits: int = 1) -> dict[str, Any]:
    """Each cheque presented again after it came back, and how it stands now.

    A returned cheque is a customer whose account was short on the day. The same
    cheque returned twice is a customer who is paying with paper the bank has
    already refused, and the desk should hear about the second attempt rather than
    the fourth.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT a.id, a.ts, a.actor, a.detail_json,
               ch.id AS cheque_id, ch.reference, ch.bank, ch.due_on, ch.status,
               ch.amount_cents, ch.settled_on, cu.code AS customer_code
        FROM audit_log a
        JOIN cheques ch ON ch.id = CAST(json_extract(a.detail_json, '$.cheque') AS INTEGER)
        JOIN customers cu ON cu.id = ch.customer_id
        WHERE a.action = 'cheque.redeposited'
        ORDER BY a.id
        """,
        {},
    )
    import json

    presentations = []
    per_cheque: dict[int, dict[str, Any]] = {}
    for row in rows:
        cheque_id = int(row["cheque_id"])
        detail = json.loads(str(row["detail_json"]))
        presentations.append({**dict(row), "day": detail.get("redeposited_on", row["ts"][:10])})
        entry = per_cheque.setdefault(
            cheque_id,
            {
                "cheque": cheque_id,
                "reference": row["reference"],
                "bank": row["bank"],
                "customer": row["customer_code"],
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
                "redeposits": 0,
                "last_due_on": str(detail.get("due_on", row["due_on"])),
                "status": row["status"],
                "takers": [],
            },
        )
        entry["redeposits"] = int(entry["redeposits"]) + 1
        entry["last_due_on"] = str(detail.get("due_on", entry["last_due_on"]))
        entry["status"] = row["status"]
        takers = entry["takers"]
        if row["actor"] not in takers:
            takers.append(str(row["actor"]))
    cheques = [entry for entry in per_cheque.values() if int(entry["redeposits"]) >= min_redeposits]
    cheques.sort(key=lambda row: (-int(row["redeposits"]), -int(row["amount_cents"])))
    months = by_month(
        [p for p in presentations if per_cheque[p["cheque_id"]]["redeposits"] >= min_redeposits],
        date_key="day",
        count_key="cheques",
    )
    by_customer: dict[str, dict[str, Any]] = {}
    for entry in cheques:
        bucket = by_customer.setdefault(
            str(entry["customer"]),
            {"customer": str(entry["customer"]), "cheques": 0, "redeposits": 0, "held_cents": 0},
        )
        bucket["cheques"] = int(bucket["cheques"]) + 1
        bucket["redeposits"] = int(bucket["redeposits"]) + int(entry["redeposits"])
        if entry["status"] == "held":
            bucket["held_cents"] = int(bucket["held_cents"]) + int(entry["amount_cents"])
    customers = [
        {
            "customer": bucket["customer"],
            "cheques": bucket["cheques"],
            "redeposits": bucket["redeposits"],
            "held": format_cents(int(bucket["held_cents"])),
            "held_cents": int(bucket["held_cents"]),
        }
        for bucket in by_customer.values()
    ]
    customers.sort(key=lambda row: (-int(row["redeposits"]), -int(row["held_cents"])))
    return {
        "min_redeposits": min_redeposits,
        "cheques": cheques,
        "count": len(cheques),
        "redeposits": sum(int(entry["redeposits"]) for entry in cheques),
        "held_cents": sum(
            int(entry["amount_cents"]) for entry in cheques if entry["status"] == "held"
        ),
        "held": format_cents(
            sum(int(entry["amount_cents"]) for entry in cheques if entry["status"] == "held")
        ),
        "by_customer": customers,
        "by_month": months,
    }


__all__ = ["cheque_redeposits"]
