"""The cheques that came back, and who keeps giving them.

A single returned cheque is a bad week. Two from the same customer in a quarter is
a decision about how that account pays from now on, and the desk can only make it
if the bounces are counted rather than remembered.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import parse_date
from demurly.domain.money import format_cents
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import cheques as cheques_store
from demurly.store.db import Database


def cheque_bounces(db: Database, *, since: str | None = None, min_count: int = 1) -> dict[str, Any]:
    """The cheques that came back, rolled up per customer and per month."""
    if min_count < 1:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, "min_count must be at least one", field="min_count"
        )
    start = None if since is None else parse_date(since, field="since").isoformat()
    rows = cheques_store.settled_cheques(db.connection, status="bounced", since=start)
    bounces = [
        {
            "cheque": int(row["id"]),
            "customer": row["customer_code"],
            "reference": row["reference"],
            "bank": row["bank"],
            "amount": format_cents(int(row["amount_cents"])),
            "amount_cents": int(row["amount_cents"]),
            "due_on": row["due_on"],
            "bounced_on": row["settled_on"],
            "reason": row["note"],
            "replaced_by": row["replaced_by"],
        }
        for row in rows
    ]
    by_customer: dict[str, dict[str, Any]] = {}
    by_month: dict[str, dict[str, Any]] = {}
    by_reason: dict[str, dict[str, Any]] = {}
    by_bank: dict[str, dict[str, Any]] = {}
    for bounce in bounces:
        code = str(bounce["customer"])
        bucket = by_customer.setdefault(
            code, {"customer": code, "bounces": 0, "amount_cents": 0, "last_bounced_on": None}
        )
        bucket["bounces"] = int(bucket["bounces"]) + 1
        bucket["amount_cents"] = int(bucket["amount_cents"]) + int(bounce["amount_cents"])
        bucket["last_bounced_on"] = bucket["last_bounced_on"] or bounce["bounced_on"]
        month = str(bounce["bounced_on"])[:7]
        month_bucket = by_month.setdefault(month, {"month": month, "bounces": 0, "amount_cents": 0})
        month_bucket["bounces"] = int(month_bucket["bounces"]) + 1
        month_bucket["amount_cents"] = int(month_bucket["amount_cents"]) + int(
            bounce["amount_cents"]
        )
        bank = str(bounce["bank"] or "").strip() or "bank not recorded"
        bank_bucket = by_bank.setdefault(
            bank, {"bank": bank, "bounces": 0, "amount_cents": 0, "customers": set()}
        )
        bank_bucket["bounces"] = int(bank_bucket["bounces"]) + 1
        bank_bucket["amount_cents"] = int(bank_bucket["amount_cents"]) + int(bounce["amount_cents"])
        bank_bucket["customers"].add(str(bounce["customer"]))
        reason = _reason(str(bounce["reason"]))
        reason_bucket = by_reason.setdefault(
            reason, {"reason": reason, "bounces": 0, "amount_cents": 0, "customers": set()}
        )
        reason_bucket["bounces"] = int(reason_bucket["bounces"]) + 1
        reason_bucket["amount_cents"] = int(reason_bucket["amount_cents"]) + int(
            bounce["amount_cents"]
        )
        reason_bucket["customers"].add(str(bounce["customer"]))
    customers = [
        {
            "customer": bucket["customer"],
            "bounces": bucket["bounces"],
            "amount": format_cents(int(bucket["amount_cents"])),
            "amount_cents": int(bucket["amount_cents"]),
            "last_bounced_on": bucket["last_bounced_on"],
        }
        for bucket in by_customer.values()
        if int(bucket["bounces"]) >= min_count
    ]
    customers.sort(key=lambda row: (-int(row["bounces"]), -int(row["amount_cents"])))
    months = [
        {
            "month": bucket["month"],
            "bounces": bucket["bounces"],
            "amount": format_cents(int(bucket["amount_cents"])),
        }
        for bucket in sorted(by_month.values(), key=lambda bucket: bucket["month"], reverse=True)
    ]
    reasons = [
        {
            "reason": bucket["reason"],
            "bounces": bucket["bounces"],
            "customers": len(bucket["customers"]),
            "amount": format_cents(int(bucket["amount_cents"])),
            "amount_cents": int(bucket["amount_cents"]),
        }
        for bucket in by_reason.values()
    ]
    reasons.sort(key=lambda row: (-int(row["bounces"]), -int(row["amount_cents"])))
    banks = [
        {
            "bank": bucket["bank"],
            "bounces": bucket["bounces"],
            "customers": len(bucket["customers"]),
            "amount": format_cents(int(bucket["amount_cents"])),
            "amount_cents": int(bucket["amount_cents"]),
        }
        for bucket in by_bank.values()
    ]
    banks.sort(key=lambda row: (-int(row["bounces"]), -int(row["amount_cents"])))
    return {
        "since": start,
        "min_count": min_count,
        "bounces": bounces,
        "count": len(bounces),
        "amount": format_cents(sum(int(bounce["amount_cents"]) for bounce in bounces)),
        "amount_cents": sum(int(bounce["amount_cents"]) for bounce in bounces),
        "by_customer": customers,
        "by_month": months,
        "by_reason": reasons,
        "by_bank": banks,
    }


def _reason(note: str) -> str:
    """The bank's words, shortened to the part that says why the paper came back.

    A cashier types the note in a hurry, so the same return arrives as "insufficient
    funds", "returned: insufficient funds" and "insufficient funds - told customer".
    The first clause is the reason; the rest is what the desk did about it.
    """
    head = note.split(":")[-1].split(";")[0].split(" - ")[0].strip().lower()
    return head or "no reason recorded"


__all__ = ["cheque_bounces"]
