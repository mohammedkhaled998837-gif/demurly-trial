"""Credit limits, and every time somebody moved one.

A limit is the one number on an account that decides how much money the desk is
willing to have at risk, and it moves for reasons that are never in the customer
record: a good quarter, a new owner, a promise that was kept. Changing it through
the general customer editor records that something changed but not why, so a
review a year later finds a limit nobody can defend. This is the change with a
reason attached, and the history that puts those changes next to each other.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents, parse_cents
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit
from demurly.store import customers as customer_store
from demurly.store.db import Database

ACTION = "customer.limit_changed"


def change_limit(
    db: Database,
    *,
    actor: str,
    customer_code: str,
    amount: str,
    reason: str,
) -> dict[str, Any]:
    """Set an account's credit limit, with the reason it moved written down.

    A limit can go down as well as up, and a drop is the one that has to be
    explained: it stops a customer's bookings, so the reason is what the desk
    shows when the customer calls.
    """
    justification = reason.strip()
    if not justification:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            "a credit limit changes for a reason; pass --reason",
            field="reason",
        )
    cents = parse_cents(amount, field="amount")
    if cents < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, "a credit limit cannot be negative", field="amount"
        )
    with db.transaction() as conn:
        customer = customer_store.get_customer(conn, customer_code)
        before = int(customer["credit_limit_cents"])
        if before == cents:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"{customer['code']} already has a limit of {format_cents(before)}",
                field="amount",
            )
        customer_store.update_customer(
            conn,
            int(customer["id"]),
            name=None,
            billing_email=None,
            payment_terms_days=None,
            discount_bp=None,
            credit_limit_cents=cents,
            active=None,
        )
        audit.record(
            conn,
            actor=actor,
            action=ACTION,
            entity="customer",
            entity_id=int(customer["id"]),
            detail={
                "code": customer["code"],
                "from_cents": before,
                "to_cents": cents,
                "reason": justification,
            },
        )
        return {
            "customer": customer["code"],
            "from": format_cents(before),
            "from_cents": before,
            "to": format_cents(cents),
            "to_cents": cents,
            "direction": "raised" if cents > before else "lowered",
            "reason": justification,
        }


def limit_history(
    db: Database, *, customer_code: str | None = None, limit: int = 200
) -> dict[str, Any]:
    """Every recorded limit change, newest first, with who made it and why.

    Only changes made through this command appear: a limit edited through the
    customer editor is a different audit row and is reported there. Mixing the two
    would give a history where half the rows have no reason and the reader cannot
    tell which half.
    """
    conn = db.connection
    wanted = None if customer_code is None else customer_store.get_customer(conn, customer_code)
    rows = audit.recent(conn, limit=max(1, limit))
    changes = []
    for row in rows:
        if row["action"] != ACTION:
            continue
        if wanted is not None and int(row["entity_id"]) != int(wanted["id"]):
            continue
        detail = row["detail"]
        changes.append(
            {
                "customer": detail.get("code"),
                "from": format_cents(int(detail.get("from_cents", 0))),
                "to": format_cents(int(detail.get("to_cents", 0))),
                "from_cents": int(detail.get("from_cents", 0)),
                "to_cents": int(detail.get("to_cents", 0)),
                "direction": "raised"
                if int(detail.get("to_cents", 0)) > int(detail.get("from_cents", 0))
                else "lowered",
                "reason": detail.get("reason", ""),
                "actor": row["actor"],
                "at": row["ts"],
            }
        )
    by_month: dict[str, dict[str, Any]] = {}
    for change in changes:
        month = str(change["at"])[:7]
        bucket = by_month.setdefault(
            month, {"month": month, "changes": 0, "raised": 0, "lowered": 0, "net_cents": 0}
        )
        bucket["changes"] = int(bucket["changes"]) + 1
        bucket["net_cents"] = (
            int(bucket["net_cents"]) + int(change["to_cents"]) - int(change["from_cents"])
        )
        if change["direction"] == "raised":
            bucket["raised"] = int(bucket["raised"]) + 1
        else:
            bucket["lowered"] = int(bucket["lowered"]) + 1
    months = [
        {
            "month": bucket["month"],
            "changes": bucket["changes"],
            "raised": bucket["raised"],
            "lowered": bucket["lowered"],
            "net_cents": int(bucket["net_cents"]),
            "net": format_cents(int(bucket["net_cents"])),
        }
        for bucket in sorted(by_month.values(), key=lambda item: str(item["month"]))
    ]
    return {
        "customer": None if wanted is None else wanted["code"],
        "by_month": months,
        "changes": changes,
        "count": len(changes),
        "raised": sum(1 for row in changes if row["direction"] == "raised"),
        "lowered": sum(1 for row in changes if row["direction"] == "lowered"),
    }


__all__ = ["ACTION", "change_limit", "limit_history"]
