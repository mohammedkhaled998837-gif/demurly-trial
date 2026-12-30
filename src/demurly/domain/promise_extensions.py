"""Promises that moved more than once: the customer who keeps asking for Friday."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def promise_extensions(db: Database, *, min_extensions: int = 1) -> dict[str, Any]:
    """How often each promise moved, who moved it, and how it ended.

    One extension is a customer with a cash-flow week. Three on the same promise is
    a customer who has learned that asking moves the date, and the report counts
    them so the desk argues about the third rather than discovering the sixth.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT a.id, a.ts, a.actor, a.detail_json,
               p.id AS promise_id, p.promised_on, p.amount_cents, p.kept_on, p.broken_on,
               v.number AS invoice_number, cu.code AS customer_code
        FROM audit_log a
        JOIN payment_promises p ON p.id = CAST(json_extract(a.detail_json, '$.promise') AS INTEGER)
        JOIN invoices v ON v.id = p.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE a.action = 'promise.extended'
        ORDER BY a.id
        """,
        {},
    )
    import json

    per_promise: dict[int, dict[str, Any]] = {}
    for row in rows:
        promise_id = int(row["promise_id"])
        detail = json.loads(str(row["detail_json"]))
        entry = per_promise.setdefault(
            promise_id,
            {
                "promise": promise_id,
                "invoice": row["invoice_number"],
                "customer": row["customer_code"],
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
                "extensions": 0,
                "first_from": str(detail.get("from", "")),
                "last_to": str(detail.get("to", "")),
                "actors": [],
                "reasons": [],
                "last_moved_at": str(row["ts"]),
            },
        )
        entry["extensions"] = int(entry["extensions"]) + 1
        entry["last_to"] = str(detail.get("to", ""))
        entry["last_moved_at"] = str(row["ts"])
        actors = entry["actors"]
        if row["actor"] not in actors:
            actors.append(str(row["actor"]))
        reasons = entry["reasons"]
        reason = str(detail.get("reason", "")).strip()
        if reason and reason not in reasons:
            reasons.append(reason)
        entry["state"] = (
            "kept"
            if row["kept_on"] is not None
            else ("broken" if row["broken_on"] is not None else "open")
        )
    promises = [
        entry for entry in per_promise.values() if int(entry["extensions"]) >= min_extensions
    ]
    promises.sort(key=lambda row: (-int(row["extensions"]), -int(row["amount_cents"])))
    by_month: dict[str, dict[str, Any]] = {}
    for entry in promises:
        month = str(entry["last_moved_at"])[:7]
        bucket = by_month.setdefault(month, {"month": month, "promises": 0, "moves": 0})
        bucket["promises"] = int(bucket["promises"]) + 1
        bucket["moves"] = int(bucket["moves"]) + int(entry["extensions"])
    months = [
        {
            "month": bucket["month"],
            "promises": bucket["promises"],
            "moves": bucket["moves"],
        }
        for bucket in sorted(by_month.values(), key=lambda item: str(item["month"]))
    ]
    by_customer: dict[str, dict[str, Any]] = {}
    for entry in promises:
        bucket = by_customer.setdefault(
            str(entry["customer"]), {"customer": str(entry["customer"]), "promises": 0, "moves": 0}
        )
        bucket["promises"] = int(bucket["promises"]) + 1
        bucket["moves"] = int(bucket["moves"]) + int(entry["extensions"])
    customers = sorted(
        by_customer.values(), key=lambda row: (-int(row["moves"]), str(row["customer"]))
    )
    return {
        "min_extensions": min_extensions,
        "promises": promises,
        "count": len(promises),
        "moves": sum(int(entry["extensions"]) for entry in promises),
        "repeated": sum(1 for entry in promises if int(entry["extensions"]) > 1),
        "by_customer": customers,
        "by_month": months,
    }


__all__ = ["promise_extensions"]
