"""Instalment plans: an overdue invoice split into dated parts.

A customer who cannot pay forty thousand this month can usually pay ten thousand
over four, and a desk that refuses the plan collects nothing while the invoice
ages into a write-off. The plan is the agreement written down: what is due when,
what has been paid, and what happens to the dunning run while it holds.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import add_days, days_between, event_date, format_date, parse_date
from demurly.domain.identifiers import require_text
from demurly.domain.invoice_guards import require_live_invoice
from demurly.domain.money import format_cents
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, billing, receipts
from demurly.store import instalments as plans_store
from demurly.store.db import Database

MAX_PARTS = 24


def create_plan(
    db: Database,
    *,
    actor: str,
    invoice_number: str,
    parts: int,
    first_due: str,
    interval_days: int = 30,
    note: str = "",
) -> dict[str, Any]:
    """Split what an invoice still owes into dated parts.

    The parts are equal to the cent and the last one takes the remainder, so the
    plan adds up to the balance rather than to a rounded version of it. One plan
    at a time: a second plan on the same invoice is refused, because two plans are
    two answers to "when will this be paid".
    """
    if not 1 <= parts <= MAX_PARTS:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"a plan takes 1 to {MAX_PARTS} parts; got {parts}",
            field="parts",
        )
    if interval_days < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, "the interval cannot be negative", field="interval_days"
        )
    taker = require_text(actor, field="actor")
    start = parse_date(first_due, field="first_due")
    with db.transaction() as conn:
        invoice = billing.get_invoice(conn, invoice_number)
        require_live_invoice(invoice)
        balance = int(invoice["total_cents"]) - receipts.settled_cents(conn, int(invoice["id"]))
        if balance <= 0:
            raise DemurlyError(
                ErrorCode.INVOICE_STATE,
                f"{invoice['number']} owes nothing; there is nothing to split",
                field="invoice",
            )
        if plans_store.open_plan_for_invoice(conn, int(invoice["id"])) is not None:
            raise DemurlyError(
                ErrorCode.TRANSITION_BLOCKED,
                f"{invoice['number']} already has a plan; cancel it before agreeing another",
                field="invoice",
            )
        plan_id = plans_store.insert_plan(
            conn,
            invoice_id=int(invoice["id"]),
            created_on=format_date(start),
            created_by=taker,
            note=require_text(note, field="note", limit=500) if note else "",
        )
        share, remainder = divmod(balance, parts)
        for index in range(parts):
            amount = share + (remainder if index == parts - 1 else 0)
            plans_store.insert_instalment(
                conn,
                plan_id=plan_id,
                due_on=format_date(add_days(start, interval_days * index)),
                amount_cents=amount,
            )
        audit.record(
            conn,
            actor=taker,
            action="plan.created",
            entity="invoice",
            entity_id=int(invoice["id"]),
            detail={"plan": plan_id, "parts": parts, "balance_cents": balance},
        )
        return plan_view(db, plan_id=plan_id, as_of=format_date(start))


def revise_plan(
    db: Database,
    *,
    actor: str,
    plan_id: int,
    parts: int,
    first_due: str,
    interval_days: int = 30,
    note: str = "",
    revised_on: str | None = None,
) -> dict[str, Any]:
    """Agree a new schedule for the same debt, in one move.

    A customer who misses two parts and offers a smaller amount over a longer
    period is renegotiating, not defaulting. Doing it as cancel-then-open by hand
    leaves a window where the invoice has no plan at all, and a dunning run that
    happens in that window chases a customer who is mid-conversation.
    """
    day = format_date(parse_date(revised_on, field="revised_on")) if revised_on else None
    with db.transaction() as conn:
        plan = plans_store.get_plan(conn, plan_id)
        if plan["cancelled_on"] is not None:
            raise DemurlyError(
                ErrorCode.TRANSITION_BLOCKED,
                f"plan #{plan_id} was cancelled on {plan['cancelled_on']}",
                field="plan",
            )
        invoice_number = str(plan["invoice_number"])
        old_parts = plans_store.instalments_for(conn, plan_id)
        remaining = sum(
            int(part["amount_cents"]) for part in old_parts if part["settled_on"] is None
        )
        if remaining <= 0:
            raise DemurlyError(
                ErrorCode.INVOICE_STATE,
                f"plan #{plan_id} has nothing left to renegotiate",
                field="plan",
            )
        plans_store.cancel(
            conn,
            plan_id=plan_id,
            cancelled_on=day or format_date(parse_date(first_due, field="first_due")),
            reason=f"revised: {note}" if note else "revised",
        )
    new_plan = create_plan(
        db,
        actor=actor,
        invoice_number=invoice_number,
        parts=parts,
        first_due=first_due,
        interval_days=interval_days,
        note=note,
    )
    new_plan["replaced_plan"] = plan_id
    new_plan["revised_from_cents"] = remaining
    return new_plan


def settle_instalment(
    db: Database, *, actor: str, instalment_id: int, settled_on: str
) -> dict[str, Any]:
    """Mark one part of a plan as paid.

    Settling a part that is already settled is refused rather than ignored: a
    second click that quietly does nothing is how two people record the same
    money twice.
    """
    taker = require_text(actor, field="actor")
    day = format_date(event_date(settled_on, field="settled_on"))
    with db.transaction() as conn:
        instalment = plans_store.get_instalment(conn, instalment_id)
        if instalment["settled_on"] is not None:
            raise DemurlyError(
                ErrorCode.TRANSITION_BLOCKED,
                f"instalment #{instalment_id} was settled on {instalment['settled_on']}",
                field="instalment",
            )
        plans_store.settle(conn, instalment_id=instalment_id, settled_on=day)
        audit.record(
            conn,
            actor=taker,
            action="plan.settled",
            entity="invoice",
            entity_id=int(instalment["invoice_id"]),
            detail={"instalment": instalment_id, "settled_on": day},
        )
        plan_id = int(instalment["plan_id"])
    return plan_view(db, plan_id=plan_id, as_of=day)


def cancel_plan(
    db: Database, *, actor: str, plan_id: int, reason: str, cancelled_on: str
) -> dict[str, Any]:
    """Cancel a plan, putting the invoice back in the dunning run."""
    taker = require_text(actor, field="actor")
    day = format_date(parse_date(cancelled_on, field="cancelled_on"))
    with db.transaction() as conn:
        plan = plans_store.get_plan(conn, plan_id)
        if plan["cancelled_on"] is not None:
            raise DemurlyError(
                ErrorCode.TRANSITION_BLOCKED,
                f"plan #{plan_id} was cancelled on {plan['cancelled_on']}",
                field="plan",
            )
        plans_store.cancel(
            conn,
            plan_id=plan_id,
            cancelled_on=day,
            reason=require_text(reason, field="reason", limit=500),
        )
        audit.record(
            conn,
            actor=taker,
            action="plan.cancelled",
            entity="invoice",
            entity_id=int(plan["invoice_id"]),
            detail={"plan": plan_id, "reason": reason},
        )
    return plan_view(db, plan_id=plan_id, as_of=day)


def settle_from_payment(
    db: Database, *, customer_id: int, amount_cents: int, paid_on: str
) -> dict[str, Any]:
    """Stamp the parts of a plan that the money just received covers.

    A part that was paid but never stamped reads as a broken agreement, and the
    desk chases a customer who has already paid. The parts are settled in the
    order they fell due, and only whole parts: a part half covered stays open
    rather than showing a settled amount the plan never agreed to.
    """
    day = format_date(event_date(paid_on, field="paid_on"))
    settled: list[int] = []
    remaining = amount_cents
    with db.transaction() as conn:
        for part in plans_store.open_parts_for_customer(conn, customer_id):
            amount = int(part["amount_cents"])
            if amount > remaining:
                break
            plans_store.settle(conn, instalment_id=int(part["id"]), settled_on=day)
            remaining -= amount
            settled.append(int(part["id"]))
    return {"settled": settled, "settled_count": len(settled), "left_cents": remaining}


def pause_plan(
    db: Database,
    *,
    actor: str,
    plan_id: int,
    days: int,
    reason: str,
    paused_on: str | None = None,
) -> dict[str, Any]:
    """Move what is left of a plan later, without breaking the agreement.

    A customer who asks for a month is not asking to renegotiate the debt, only
    the calendar, and the difference matters: revising the plan cancels it and
    opens another, which shows up as a lost plan and hides a customer who is
    still paying. A pause moves only the parts nobody has paid yet, keeps the day
    each paid part was paid on, and writes the reason onto the plan.
    """
    if not 1 <= days <= 180:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, "a pause is between one and 180 days", field="days"
        )
    justification = require_text(reason, field="reason", limit=500)
    mover = require_text(actor, field="actor")
    from demurly.domain.reporting import today as reporting_today

    day = (
        format_date(parse_date(paused_on, field="paused_on"))
        if paused_on
        else format_date(reporting_today())
    )
    with db.transaction() as conn:
        plan = plans_store.get_plan(conn, plan_id)
        if plan["cancelled_on"] is not None:
            raise DemurlyError(
                ErrorCode.TRANSITION_BLOCKED,
                f"plan #{plan_id} was cancelled on {plan['cancelled_on']}",
                field="plan",
            )
        moved = plans_store.shift_open_parts(conn, plan_id=plan_id, days=days)
        if moved == 0:
            raise DemurlyError(
                ErrorCode.INVOICE_STATE,
                f"plan #{plan_id} has nothing left to pause",
                field="plan",
            )
        plans_store.note(conn, plan_id=plan_id, note=f"paused {days}d on {day}: {justification}")
        audit.record(
            conn,
            actor=mover,
            action="plan.paused",
            entity="plan",
            entity_id=plan_id,
            detail={"days": days, "parts": moved, "reason": justification},
        )
    return plan_view(db, plan_id=plan_id, as_of=day)


def plan_view(db: Database, *, plan_id: int, as_of: str) -> dict[str, Any]:
    """One plan with its parts, what is paid and what is overdue."""
    day = parse_date(as_of, field="as_of")
    conn = db.connection
    plan = plans_store.get_plan(conn, plan_id)
    rows = plans_store.instalments_for(conn, plan_id)
    parts = []
    paid_cents = 0
    overdue_cents = 0
    for row in rows:
        settled = row["settled_on"] is not None
        if settled:
            paid_cents += int(row["amount_cents"])
        late = days_between(parse_date(row["due_on"], field="due_on"), day)
        if not settled and late > 0:
            overdue_cents += int(row["amount_cents"])
        parts.append(
            {
                "id": int(row["id"]),
                "due_on": row["due_on"],
                "amount": format_cents(int(row["amount_cents"])),
                "amount_cents": int(row["amount_cents"]),
                "settled_on": row["settled_on"],
                "days_left": -late if not settled else None,
                "overdue": (not settled) and late > 0,
            }
        )
    total_cents = sum(int(row["amount_cents"]) for row in rows)
    return {
        "plan_id": int(plan["id"]),
        "invoice": plan["invoice_number"],
        "customer": plan["customer_code"],
        "created_on": plan["created_on"],
        "note": plan["note"],
        "cancelled_on": plan["cancelled_on"],
        "cancel_reason": plan["cancel_reason"],
        "parts": parts,
        "total": format_cents(total_cents),
        "total_cents": total_cents,
        "paid": format_cents(paid_cents),
        "paid_cents": paid_cents,
        "overdue": format_cents(overdue_cents),
        "overdue_cents": overdue_cents,
        "open": plan["cancelled_on"] is None,
    }


def instalment_plans(
    db: Database,
    *,
    as_of: str,
    open_only: bool = True,
    customer_code: str | None = None,
    slipped_only: bool = False,
    due_within: int | None = None,
) -> dict[str, Any]:
    """Every plan, with what is due next and what is already late.

    A plan is only a plan while somebody watches it: the report answers which
    plans are being kept, which have slipped, and what the desk has agreed to
    collect in parts.
    """
    day = parse_date(as_of, field="as_of")
    wanted = (
        None if customer_code is None else require_text(customer_code, field="customer").upper()
    )
    with db.transaction() as conn:
        rows = plans_store.list_plans(conn, open_only=open_only)
    plans = [
        plan_view(db, plan_id=int(row["id"]), as_of=day.isoformat())
        for row in rows
        if wanted is None or str(row["customer_code"]).upper() == wanted
    ]
    for plan in plans:
        outstanding = [part for part in plan["parts"] if part["settled_on"] is None]
        plan["next_due"] = outstanding[0]["due_on"] if outstanding else None
        plan["parts_left"] = len(outstanding)
    from demurly.domain.segments import roll_up, segment_map

    by_segment = roll_up(
        plans,
        segments=segment_map(db),
        cents_keys=("total_cents", "paid_cents", "overdue_cents"),
        count_key="parts_left",
    )
    plans.sort(key=lambda plan: (plan["next_due"] is None, plan["next_due"] or ""))
    if slipped_only:
        plans = [plan for plan in plans if int(plan["overdue_cents"]) > 0]
    if due_within is not None:
        plans = [
            plan
            for plan in plans
            if plan["next_due"] is not None
            and days_between(day, parse_date(plan["next_due"], field="next_due")) <= due_within
        ]
    return {
        "as_of": format_date(day),
        "customer": wanted,
        "open_only": open_only,
        "plans": plans,
        "count": len(plans),
        "by_segment": by_segment,
        "slipped_only": slipped_only,
        "due_within": due_within,
        "slipped": [plan["plan_id"] for plan in plans if int(plan["overdue_cents"]) > 0],
        "slipped_count": sum(1 for plan in plans if int(plan["overdue_cents"]) > 0),
        "by_customer": _plans_by_customer(plans),
        "scheduled_cents": sum(
            int(part["amount_cents"])
            for plan in plans
            for part in plan["parts"]
            if part["settled_on"] is None
        ),
    }


__all__ = [
    "MAX_PARTS",
    "cancel_plan",
    "create_plan",
    "instalment_plans",
    "plan_view",
    "revise_plan",
    "settle_from_payment",
    "settle_instalment",
]


def _plans_by_customer(plans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Plans grouped by account, with what is still to collect and what is late.

    A customer with three plans running is a customer whose whole book is on terms,
    and the account view is the one a controller reads before agreeing to a fourth.
    """
    buckets: dict[str, dict[str, Any]] = {}
    for plan in plans:
        code = str(plan["customer"])
        bucket = buckets.setdefault(
            code,
            {
                "customer": code,
                "plans": 0,
                "outstanding_cents": 0,
                "overdue_cents": 0,
                "next_due": None,
            },
        )
        bucket["plans"] = int(bucket["plans"]) + 1
        bucket["outstanding_cents"] = int(bucket["outstanding_cents"]) + (
            int(plan["total_cents"]) - int(plan["paid_cents"])
        )
        bucket["overdue_cents"] = int(bucket["overdue_cents"]) + int(plan["overdue_cents"])
        if plan["next_due"] is not None and (
            bucket["next_due"] is None or str(plan["next_due"]) < str(bucket["next_due"])
        ):
            bucket["next_due"] = plan["next_due"]
    rows = [
        {
            "customer": bucket["customer"],
            "plans": bucket["plans"],
            "outstanding": format_cents(int(bucket["outstanding_cents"])),
            "overdue": format_cents(int(bucket["overdue_cents"])),
            "overdue_cents": int(bucket["overdue_cents"]),
            "next_due": bucket["next_due"],
        }
        for bucket in buckets.values()
    ]
    rows.sort(key=lambda row: (-int(row["overdue_cents"]), -int(row["plans"])))
    return rows
