"""The register reports: the cheque drawer and the plans in force.

These two read registers rather than ledgers, and a controller opens them on a
different errand from the credit review, so they live in their own module and are
attached to the same report group.
"""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import as_of_option, customer_option
from demurly.cli.render import emit, table
from demurly.domain import reporting
from demurly.domain.money import format_cents


@click.command("instalments")
@as_of_option
@customer_option
@click.option(
    "--all",
    "all_plans",
    is_flag=True,
    help="Include the plans that were cancelled.",
)
@click.option(
    "--slipped",
    "slipped_only",
    is_flag=True,
    help="Only the plans with a part past its date.",
)
@click.option(
    "--due-within",
    "due_within",
    default=None,
    type=int,
    help="Only the plans whose next part falls due in this many days.",
)
@click.option(
    "--by-segment",
    "by_segment",
    is_flag=True,
    help="Roll the plans up by trade: how much is being collected in parts.",
)
@click.option(
    "--by-customer",
    "by_customer",
    is_flag=True,
    help="Roll the plans up by account: what each customer is paying in parts.",
)
@click.pass_obj
def report_instalments(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    all_plans: bool,
    slipped_only: bool,
    due_within: int | None,
    by_segment: bool,
    by_customer: bool,
) -> None:
    """The plans in force: what is due next, what is paid, what slipped."""
    from demurly.domain.instalments import instalment_plans

    payload = instalment_plans(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        open_only=not all_plans,
        customer_code=customer_code,
        slipped_only=slipped_only,
        due_within=due_within,
    )
    if by_customer:
        text = table(
            payload["by_customer"], ["customer", "plans", "outstanding", "overdue", "next_due"]
        )
    elif by_segment:
        text = table(
            payload["by_segment"], ["segment", "plans", "parts_left", "total", "paid", "overdue"]
        )
    else:
        text = table(
            payload["plans"],
            [
                "plan_id",
                "invoice",
                "customer",
                "total",
                "paid",
                "overdue",
                "next_due",
                "parts_left",
            ],
        )
    text += f"\ncount\t{payload['count']}"
    text += f"\nslipped\t{payload['slipped_count']}"
    text += f"\nscheduled\t{format_cents(payload['scheduled_cents'])}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("cheques")
@as_of_option
@customer_option
@click.option(
    "--status",
    "status",
    default=None,
    type=click.Choice(("held", "cleared", "bounced", "cancelled")),
    help="One state of the drawer only.",
)
@click.option("--due-within", "due_within", default=None, type=int)
@click.option(
    "--by-bank",
    "by_bank",
    is_flag=True,
    help="Roll the held cheques up per bank instead of listing them.",
)
@click.option(
    "--maturity",
    "maturity",
    is_flag=True,
    help="Count the held cheques in bands by how soon they can be presented.",
)
@click.option(
    "--by-customer",
    "by_customer",
    is_flag=True,
    help="Roll the held cheques up per account instead of listing them.",
)
@click.pass_obj
def report_cheques(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    status: str | None,
    due_within: int | None,
    by_bank: bool,
    maturity: bool,
    by_customer: bool,
) -> None:
    """The cheque drawer: what is held, what is due, what came back."""
    from demurly.domain.cheques import cheque_register

    payload = cheque_register(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        customer_code=customer_code,
        status=status,
        due_within=due_within,
    )
    if by_customer:
        text = table(payload["by_customer"], ["customer", "cheques", "amount", "earliest_due"])
    elif maturity:
        text = table(payload["maturity"], ["band", "cheques", "amount"])
    elif by_bank:
        text = table(payload["by_bank"], ["bank", "cheques", "amount", "earliest_due"])
    else:
        text = table(
            payload["cheques"],
            ["id", "customer", "reference", "due_on", "amount", "status", "days_left"],
        )
    text += f"\ncount\t{payload['count']}"
    text += f"\nheld\t{payload['held']}"
    text += f"\noverdue\t{payload['overdue']}"
    text += f"\ndue_soon\t{payload['due_soon']}"
    text += f"\nbounced\t{payload['bounced']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("plans-lost")
@click.option(
    "--since", "since", default=None, help="Only the plans cancelled on or after this day."
)
@click.option("--top", "top", default=None, type=int, help="Only the newest N.")
@click.option(
    "--by-customer", "by_customer", is_flag=True, help="Roll the lost plans up by account."
)
@click.option(
    "--by-actor", "by_actor", is_flag=True, help="Roll the lost plans up by who cancelled."
)
@click.pass_obj
def report_plans_lost(
    runtime: Runtime, since: str | None, top: int | None, by_customer: bool, by_actor: bool
) -> None:
    """The plans that were cancelled, by reason and by month."""
    from demurly.domain.plan_losses import plan_losses

    payload = plan_losses(runtime.open(), since=since, top=top)
    if by_actor:
        text = table(payload["by_actor"], ["cancelled_by", "plans", "unpaid"])
    elif by_customer:
        text = table(payload["by_customer"], ["customer", "plans", "unpaid"])
    else:
        text = table(payload["losses"], ["plan_id", "customer", "cancelled_on", "unpaid", "reason"])
        text += "\n" + table(payload["by_reason"], ["reason", "plans", "unpaid"])
        text += "\n" + table(payload["by_month"], ["month", "plans", "unpaid"])
    text += f"\ncount\t{payload['count']}"
    text += f"\nunpaid\t{payload['unpaid']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("cheque-bounces")
@click.option(
    "--since", "since", default=None, help="Only the cheques returned on or after this day."
)
@click.option(
    "--min-count",
    "min_count",
    default=1,
    show_default=True,
    type=int,
    help="Only repeat offenders.",
)
@click.option(
    "--by-reason", "by_reason", is_flag=True, help="Group the returns by what the bank said."
)
@click.option("--by-bank", "by_bank", is_flag=True, help="Group the returns by the bank on them.")
@click.pass_obj
def report_cheque_bounces(
    runtime: Runtime, since: str | None, min_count: int, by_reason: bool, by_bank: bool
) -> None:
    """The cheques that came back, per customer and per month."""
    from demurly.domain.cheque_bounces import cheque_bounces

    payload = cheque_bounces(runtime.open(), since=since, min_count=min_count)
    if by_bank:
        text = table(payload["by_bank"], ["bank", "bounces", "customers", "amount"])
    elif by_reason:
        text = table(payload["by_reason"], ["reason", "bounces", "customers", "amount"])
    else:
        text = table(
            payload["bounces"],
            ["cheque", "customer", "reference", "amount", "bounced_on", "reason"],
        )
    text += "\n" + table(
        payload["by_customer"], ["customer", "bounces", "amount", "last_bounced_on"]
    )
    text += "\n" + table(payload["by_month"], ["month", "bounces", "amount"])
    text += f"\ncount\t{payload['count']}"
    text += f"\namount\t{payload['amount']}"
    emit(payload, as_json=runtime.as_json, text=text)


COMMANDS: tuple[click.Command, ...] = (
    report_instalments,
    report_cheques,
    report_plans_lost,
    report_cheque_bounces,
)
