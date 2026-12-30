"""Instalment plans: agreeing to take a debt in parts, and keeping the agreement.

The desk needs four moves and nothing else: agree a plan, record a part arriving,
cancel a plan that stopped being kept, and read the register. They live in their
own module because a plan is not a promise and not a payment, and the commands
that touch one should be findable together.
"""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import actor_option, customer_option
from demurly.cli.render import emit, table
from demurly.domain.instalments import (
    cancel_plan,
    create_plan,
    instalment_plans,
    plan_view,
    revise_plan,
    settle_instalment,
)
from demurly.domain.reporting import today


def register(group: click.Group) -> None:
    """Attach the plan commands to the root group."""
    group.add_command(plan_group)


@click.group("plan")
def plan_group() -> None:
    """Splitting an overdue invoice into dated parts."""


@plan_group.command("open")
@click.option("--invoice", "invoice_number", required=True, help="The invoice to split.")
@click.option("--parts", required=True, type=int, help="How many dated parts.")
@click.option("--first-due", "first_due", required=True, help="The day the first part is due.")
@click.option(
    "--interval",
    "interval_days",
    default=30,
    show_default=True,
    type=int,
    help="Days between one part and the next.",
)
@click.option("--note", default="", help="What the customer agreed to.")
@actor_option
@click.pass_obj
def plan_open(
    runtime: Runtime,
    invoice_number: str,
    parts: int,
    first_due: str,
    interval_days: int,
    note: str,
    actor: str,
) -> None:
    """Agree a plan that splits what an invoice still owes."""
    plan = create_plan(
        runtime.open(),
        actor=actor,
        invoice_number=invoice_number,
        parts=parts,
        first_due=first_due,
        interval_days=interval_days,
        note=note,
    )
    text = f"plan\t{plan['plan_id']}\ninvoice\t{plan['invoice']}\ncustomer\t{plan['customer']}"
    text += f"\ntotal\t{plan['total']}\n"
    text += table(plan["parts"], ["id", "due_on", "amount", "settled_on", "overdue"])
    emit(plan, as_json=runtime.as_json, text=text)


@plan_group.command("pause")
@click.option("--plan", "plan_id", required=True, type=int)
@click.option("--days", required=True, type=int, help="How far to move what is left.")
@click.option("--reason", required=True, help="What the customer asked for.")
@click.option("--on", "paused_on", default=None, help="The day the pause was agreed.")
@actor_option
@click.pass_obj
def plan_pause(
    runtime: Runtime, plan_id: int, days: int, reason: str, paused_on: str | None, actor: str
) -> None:
    """Move what is left of a plan later without breaking the agreement."""
    from demurly.domain.instalments import pause_plan

    plan = pause_plan(
        runtime.open(),
        actor=actor,
        plan_id=plan_id,
        days=days,
        reason=reason,
        paused_on=paused_on,
    )
    text = f"plan\t{plan['plan_id']}\tinvoice {plan['invoice']}"
    text += f"\nmoved\t{days} days\treason {reason}"
    text += "\n" + table(plan["parts"], ["id", "due_on", "amount", "settled_on", "overdue"])
    emit(plan, as_json=runtime.as_json, text=text)


@plan_group.command("revise")
@click.option("--plan", "plan_id", required=True, type=int)
@click.option("--parts", required=True, type=int, help="How many parts the new schedule has.")
@click.option("--first-due", "first_due", required=True)
@click.option("--interval", "interval_days", default=30, show_default=True, type=int)
@click.option("--on", "revised_on", default=None, help="The day the old plan was replaced.")
@click.option("--note", default="", help="What the customer asked for.")
@actor_option
@click.pass_obj
def plan_revise(
    runtime: Runtime,
    plan_id: int,
    parts: int,
    first_due: str,
    interval_days: int,
    revised_on: str | None,
    note: str,
    actor: str,
) -> None:
    """Replace a plan with a new schedule for the same debt."""
    plan = revise_plan(
        runtime.open(),
        actor=actor,
        plan_id=plan_id,
        parts=parts,
        first_due=first_due,
        interval_days=interval_days,
        note=note,
        revised_on=revised_on or today().isoformat(),
    )
    text = f"plan\t{plan['plan_id']}\nreplaced\t{plan['replaced_plan']}"
    text += f"\ntotal\t{plan['total']}\n"
    text += table(plan["parts"], ["id", "due_on", "amount", "settled_on", "overdue"])
    emit(plan, as_json=runtime.as_json, text=text)


@plan_group.command("settle")
@click.option("--instalment", "instalment_id", required=True, type=int)
@click.option("--on", "settled_on", default=None, help="The day the part arrived.")
@actor_option
@click.pass_obj
def plan_settle(runtime: Runtime, instalment_id: int, settled_on: str | None, actor: str) -> None:
    """Record one part of a plan as paid."""
    plan = settle_instalment(
        runtime.open(),
        actor=actor,
        instalment_id=instalment_id,
        settled_on=settled_on or today().isoformat(),
    )
    text = f"plan\t{plan['plan_id']}\npaid\t{plan['paid']}\noverdue\t{plan['overdue']}"
    text += f"\nparts_left\t{len([part for part in plan['parts'] if part['settled_on'] is None])}"
    emit(plan, as_json=runtime.as_json, text=text)


@plan_group.command("cancel")
@click.option("--plan", "plan_id", required=True, type=int)
@click.option("--reason", required=True, help="Why the plan stopped being kept.")
@click.option("--on", "cancelled_on", default=None, help="The day the plan was cancelled.")
@actor_option
@click.pass_obj
def plan_cancel(
    runtime: Runtime, plan_id: int, reason: str, cancelled_on: str | None, actor: str
) -> None:
    """Cancel a plan and put the invoice back in the dunning run."""
    plan = cancel_plan(
        runtime.open(),
        actor=actor,
        plan_id=plan_id,
        reason=reason,
        cancelled_on=cancelled_on or today().isoformat(),
    )
    text = f"plan\t{plan['plan_id']}\ncancelled_on\t{plan['cancelled_on']}"
    text += f"\nreason\t{plan['cancel_reason']}\npaid\t{plan['paid']}"
    emit(plan, as_json=runtime.as_json, text=text)


@plan_group.command("show")
@click.option("--plan", "plan_id", required=True, type=int)
@click.option("--as-of", "as_of", default=None, help="The day the days-left column counts to.")
@click.pass_obj
def plan_show(runtime: Runtime, plan_id: int, as_of: str | None) -> None:
    """One plan with its parts, what is paid and what is late."""
    plan = plan_view(runtime.open(), plan_id=plan_id, as_of=as_of or today().isoformat())
    text = f"plan\t{plan['plan_id']}\ninvoice\t{plan['invoice']}\ncustomer\t{plan['customer']}"
    text += f"\ntotal\t{plan['total']}\npaid\t{plan['paid']}\noverdue\t{plan['overdue']}"
    text += "\n" + table(plan["parts"], ["id", "due_on", "amount", "settled_on", "days_left"])
    emit(plan, as_json=runtime.as_json, text=text)


@plan_group.command("list")
@click.option("--all", "all_plans", is_flag=True, help="Include the plans already cancelled.")
@customer_option
@click.pass_obj
def plan_list(runtime: Runtime, all_plans: bool, customer_code: str | None) -> None:
    """The plan register, soonest due first."""
    payload = instalment_plans(
        runtime.open(),
        as_of=today().isoformat(),
        open_only=not all_plans,
        customer_code=customer_code,
    )
    text = table(
        payload["plans"],
        ["plan_id", "invoice", "customer", "total", "paid", "overdue", "next_due", "parts_left"],
    )
    text += f"\ncount\t{payload['count']}"
    text += f"\nslipped\t{payload['slipped_count']}"
    emit(payload, as_json=runtime.as_json, text=text)


__all__ = ["plan_group", "register"]
