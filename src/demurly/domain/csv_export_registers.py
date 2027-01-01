"""CSV out for the registers: the drawer, the plans and the runs worked by hand.

These files are the desk's working lists rather than a controller's review: a
list of cheques to present, the parts of a plan to expect, the letters to send.
They sit apart from the credit exports so the two families can grow separately.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from demurly.domain.csv_rows import writer as csv_writer
from demurly.store.db import Database

CHEQUE_COLUMNS = (
    "id",
    "customer",
    "reference",
    "bank",
    "received_on",
    "due_on",
    "amount",
    "status",
    "settled_on",
    "days_left",
    "note",
)

INSTALMENT_COLUMNS = (
    "plan",
    "invoice",
    "customer",
    "due_on",
    "amount",
    "settled_on",
    "overdue",
    "days_left",
)

FOLLOW_UP_COLUMNS = (
    "promise_id",
    "customer",
    "invoice",
    "promised_on",
    "promised",
    "last_chased_on",
    "next_on",
    "days_until",
    "overdue",
    "channel",
)

DUNNING_COLUMNS = (
    "customer",
    "invoices",
    "outstanding",
    "on_account",
    "oldest_days_late",
    "action",
    "stopped",
    "promised",
    "last_chased_on",
    "days_since_chase",
)


def export_follow_ups(
    db: Database,
    *,
    path: Path,
    as_of: str,
    customer_code: str | None = None,
    include_future: bool = False,
) -> dict[str, Any]:
    """Write the chase follow-ups as a CSV, soonest first.

    The file is the week's chasing: whoever works it rings the top line first,
    which is the follow-up that has been waiting longest.
    """
    from demurly.domain.promise_chases import chase_list

    payload = chase_list(
        db, as_of=as_of, customer_code=customer_code, include_future=include_future
    )
    with csv_writer(path, FOLLOW_UP_COLUMNS) as writer:
        for row in payload["follow_ups"]:
            writer.writerow({column: row[column] for column in FOLLOW_UP_COLUMNS})
    return {
        "path": str(path),
        "as_of": payload["as_of"],
        "customer": payload["customer"],
        "rows": payload["count"],
        "overdue": payload["overdue_count"],
    }


def export_dunning(
    db: Database,
    *,
    path: Path,
    as_of: str,
    min_days: int = 1,
    customer_code: str | None = None,
    quiet_days: int = 0,
    include_stopped: bool = True,
    include_planned: bool = False,
) -> dict[str, Any]:
    """Write the dunning run as a CSV, worst first.

    The file is the run itself: whoever works it sends what the action column
    says, and the quiet-days window keeps a customer from being chased twice in a
    week by two people.
    """
    from demurly.domain.dunning import dunning

    payload = dunning(
        db,
        as_of=as_of,
        min_days=min_days,
        customer_code=customer_code,
        quiet_days=quiet_days,
        include_stopped=include_stopped,
        include_planned=include_planned,
    )
    with csv_writer(path, DUNNING_COLUMNS) as writer:
        for row in payload["customers"]:
            writer.writerow({column: row[column] for column in DUNNING_COLUMNS})
    return {
        "path": str(path),
        "as_of": payload["as_of"],
        "customer": payload["customer"],
        "rows": payload["count"],
        "outstanding": payload["outstanding"],
        "actions": payload["actions"],
    }


def export_instalments(
    db: Database,
    *,
    path: Path,
    as_of: str,
    customer_code: str | None = None,
    open_only: bool = True,
) -> dict[str, Any]:
    """Write every part of every plan as a CSV, soonest due first.

    One row per part rather than one per plan: whoever works the file is chasing
    dates, and a plan collapsed to a single line hides which date slipped.
    """
    from demurly.domain.instalments import instalment_plans

    payload = instalment_plans(db, as_of=as_of, open_only=open_only, customer_code=customer_code)
    rows = 0
    with csv_writer(path, INSTALMENT_COLUMNS) as writer:
        for plan in payload["plans"]:
            for part in plan["parts"]:
                writer.writerow(
                    {
                        "plan": plan["plan_id"],
                        "invoice": plan["invoice"],
                        "customer": plan["customer"],
                        "due_on": part["due_on"],
                        "amount": part["amount"],
                        "settled_on": part["settled_on"] or "",
                        "overdue": "yes" if part["overdue"] else "no",
                        "days_left": "" if part["days_left"] is None else part["days_left"],
                    }
                )
                rows += 1
    return {
        "path": str(path),
        "as_of": payload["as_of"],
        "customer": payload["customer"],
        "rows": rows,
        "plans": payload["count"],
        "slipped": payload["slipped_count"],
    }


def export_cheques(
    db: Database,
    *,
    path: Path,
    as_of: str,
    customer_code: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    """Write the drawer as a CSV, soonest due first.

    The days-left column is the reason the file is printed: whoever presents the
    cheques works down it in order.
    """
    from demurly.domain.cheques import cheque_register

    payload = cheque_register(db, as_of=as_of, customer_code=customer_code, status=status)
    with csv_writer(path, CHEQUE_COLUMNS) as writer:
        for row in payload["cheques"]:
            writer.writerow(
                {
                    "id": row["id"],
                    "customer": row["customer"],
                    "reference": row["reference"],
                    "bank": row["bank"],
                    "received_on": row["received_on"],
                    "due_on": row["due_on"],
                    "amount": row["amount"],
                    "status": row["status"],
                    "settled_on": row["settled_on"] or "",
                    "days_left": "" if row["days_left"] is None else row["days_left"],
                    "note": row["note"],
                }
            )
    return {
        "path": str(path),
        "as_of": payload["as_of"],
        "customer": payload["customer"],
        "rows": payload["count"],
        "held": payload["held"],
        "overdue": payload["overdue"],
    }


ACCRUAL_COLUMNS = (
    "container",
    "container_type",
    "booking",
    "customer",
    "charge_kind",
    "opened_on",
    "days_open",
    "free_days",
    "billable_days",
    "accrued",
    "average_daily",
)


def export_accrual(
    db: Database,
    *,
    path: Path,
    as_of: str,
    customer_code: str | None = None,
    kind: str | None = None,
    min_days: int = 0,
) -> dict[str, Any]:
    """Write the running clocks as a CSV, biggest first.

    The file is what a controller takes to a customer meeting: every box still
    out, how long it has been out and what it would cost today.
    """
    from demurly.domain.accrual import accrual

    payload = accrual(db, as_of=as_of, customer_code=customer_code, kind=kind, min_days=min_days)
    with csv_writer(path, ACCRUAL_COLUMNS) as writer:
        for row in payload["clocks"]:
            writer.writerow({column: row[column] for column in ACCRUAL_COLUMNS})
    return {
        "path": str(path),
        "as_of": payload["as_of"],
        "customer": payload["customer"],
        "rows": payload["count"],
        "accrued": payload["accrued"],
        "unpriced": payload["unpriced_count"],
    }


PLAN_LOSS_COLUMNS = (
    "plan",
    "invoice",
    "customer",
    "created_on",
    "cancelled_on",
    "reason",
    "total",
    "paid",
    "unpaid",
)


def export_plan_losses(db: Database, *, path: Path, since: str | None = None) -> dict[str, Any]:
    """Write the cancelled plans as a CSV, newest first.

    The file is what a pricing conversation needs: what the desk agreed, when it
    ended, what the customer said at the counter and what went unpaid.
    """
    from demurly.domain.plan_losses import plan_losses

    payload = plan_losses(db, since=since)
    with csv_writer(path, PLAN_LOSS_COLUMNS) as writer:
        for row in payload["losses"]:
            writer.writerow(
                {
                    "plan": row["plan_id"],
                    "invoice": row["invoice"],
                    "customer": row["customer"],
                    "created_on": row["created_on"],
                    "cancelled_on": row["cancelled_on"],
                    "reason": row["reason"],
                    "total": row["total"],
                    "paid": row["paid"],
                    "unpaid": row["unpaid"],
                }
            )
    return {
        "path": str(path),
        "since": payload["since"],
        "rows": payload["count"],
        "unpaid": payload["unpaid"],
    }


BOUNCE_COLUMNS = (
    "cheque",
    "customer",
    "reference",
    "bank",
    "amount",
    "due_on",
    "bounced_on",
    "reason",
)


def export_cheque_bounces(
    db: Database, *, path: Path, since: str | None = None, min_count: int = 1
) -> dict[str, Any]:
    """Write the returned cheques as a CSV, newest first.

    The file goes to whoever decides how an account pays from now on: two returns
    in a quarter is a decision about the drawer, not about one cheque.
    """
    from demurly.domain.cheque_bounces import cheque_bounces

    payload = cheque_bounces(db, since=since, min_count=min_count)
    with csv_writer(path, BOUNCE_COLUMNS) as writer:
        for row in payload["bounces"]:
            writer.writerow(
                {
                    "cheque": row["cheque"],
                    "customer": row["customer"],
                    "reference": row["reference"],
                    "bank": row["bank"],
                    "amount": row["amount"],
                    "due_on": row["due_on"],
                    "bounced_on": row["bounced_on"],
                    "reason": row["reason"],
                }
            )
    return {
        "path": str(path),
        "since": payload["since"],
        "rows": payload["count"],
        "amount": payload["amount"],
    }
