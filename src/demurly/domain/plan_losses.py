"""The plans the desk lost, and what they were worth.

A plan that is cancelled is not just an agreement that ended: it is the difference
between a customer paying over four months and a customer being chased, and the
reason recorded at the counter is the only place that difference is written down.
This report groups those reasons so a controller can see whether the desk is
losing plans to the same thing every month.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import parse_date
from demurly.domain.money import format_cents
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import instalments as plans_store
from demurly.store.db import Database


def plan_losses(
    db: Database, *, since: str | None = None, top: int | None = None
) -> dict[str, Any]:
    """Cancelled plans grouped by month and by the reason recorded against them."""
    start = None if since is None else parse_date(since, field="since").isoformat()
    rows = plans_store.cancelled_plans(db.connection, since=start)
    losses = []
    for row in rows:
        total = int(row["total_cents"] or 0)
        paid = int(row["paid_cents"] or 0)
        losses.append(
            {
                "plan_id": int(row["plan_id"]),
                "invoice": row["invoice_number"],
                "customer": row["customer_code"],
                "created_on": row["created_on"],
                "cancelled_on": row["cancelled_on"],
                "reason": row["cancel_reason"],
                "total": format_cents(total),
                "total_cents": total,
                "paid": format_cents(paid),
                "unpaid_cents": total - paid,
                "unpaid": format_cents(total - paid),
            }
        )
    if top is not None:
        if top <= 0:
            raise DemurlyError(ErrorCode.INVALID_VALUE, "top must be at least one", field="top")
        losses = losses[:top]
    by_reason: dict[str, dict[str, Any]] = {}
    by_month: dict[str, dict[str, Any]] = {}
    by_customer: dict[str, dict[str, Any]] = {}
    for loss in losses:
        reason = str(loss["reason"]).split(":")[0].strip() or "no reason recorded"
        bucket = by_reason.setdefault(reason, {"reason": reason, "plans": 0, "unpaid_cents": 0})
        bucket["plans"] = int(bucket["plans"]) + 1
        bucket["unpaid_cents"] = int(bucket["unpaid_cents"]) + int(loss["unpaid_cents"])
        month = str(loss["cancelled_on"])[:7]
        month_bucket = by_month.setdefault(month, {"month": month, "plans": 0, "unpaid_cents": 0})
        month_bucket["plans"] = int(month_bucket["plans"]) + 1
        month_bucket["unpaid_cents"] = int(month_bucket["unpaid_cents"]) + int(loss["unpaid_cents"])
        account = by_customer.setdefault(
            str(loss["customer"]),
            {"customer": str(loss["customer"]), "plans": 0, "unpaid_cents": 0},
        )
        account["plans"] = int(account["plans"]) + 1
        account["unpaid_cents"] = int(account["unpaid_cents"]) + int(loss["unpaid_cents"])
    reasons = [
        {
            "reason": bucket["reason"],
            "plans": bucket["plans"],
            "unpaid": format_cents(int(bucket["unpaid_cents"])),
            "unpaid_cents": int(bucket["unpaid_cents"]),
        }
        for bucket in by_reason.values()
    ]
    reasons.sort(key=lambda row: (-int(row["plans"]), -int(row["unpaid_cents"])))
    months = [
        {
            "month": bucket["month"],
            "plans": bucket["plans"],
            "unpaid": format_cents(int(bucket["unpaid_cents"])),
            "unpaid_cents": int(bucket["unpaid_cents"]),
        }
        for bucket in sorted(by_month.values(), key=lambda bucket: bucket["month"], reverse=True)
    ]
    accounts = [
        {
            "customer": bucket["customer"],
            "plans": bucket["plans"],
            "unpaid": format_cents(int(bucket["unpaid_cents"])),
            "unpaid_cents": int(bucket["unpaid_cents"]),
        }
        for bucket in by_customer.values()
    ]
    accounts.sort(key=lambda row: (-int(row["plans"]), -int(row["unpaid_cents"])))
    cancelled_by = _cancelled_by(db)
    by_actor: dict[str, dict[str, Any]] = {}
    for loss in losses:
        actor = cancelled_by.get(int(loss["plan_id"]), "not recorded")
        bucket = by_actor.setdefault(actor, {"cancelled_by": actor, "plans": 0, "unpaid_cents": 0})
        bucket["plans"] = int(bucket["plans"]) + 1
        bucket["unpaid_cents"] = int(bucket["unpaid_cents"]) + int(loss["unpaid_cents"])
    actors = [
        {
            "cancelled_by": bucket["cancelled_by"],
            "plans": bucket["plans"],
            "unpaid": format_cents(int(bucket["unpaid_cents"])),
        }
        for bucket in by_actor.values()
    ]
    actors.sort(key=lambda row: (-int(row["plans"]), str(row["cancelled_by"])))
    return {
        "since": start,
        "top": top,
        "losses": losses,
        "count": len(losses),
        "unpaid_cents": sum(int(loss["unpaid_cents"]) for loss in losses),
        "unpaid": format_cents(sum(int(loss["unpaid_cents"]) for loss in losses)),
        "by_reason": reasons,
        "by_month": months,
        "by_customer": accounts,
        "by_actor": actors,
    }


__all__ = ["plan_losses"]


def _cancelled_by(db: Database) -> dict[int, str]:
    """Who cancelled each plan, read from the audit trail that recorded the act.

    The plan row keeps the day and the reason but not the hand, because the audit
    row is where every hand is named; reading it back is how the report can say who
    gives up on an agreement.
    """
    from demurly.store.query import fetch_all

    rows = fetch_all(
        db.connection,
        """
        SELECT entity_id, actor FROM audit_log
        WHERE action = 'plan.cancelled'
        ORDER BY id
        """,
        {},
    )
    return {int(row["entity_id"]): str(row["actor"]) for row in rows}
