"""The desk's forward view: the week's forecast and what a dispute has frozen.

Both read the same ledgers as the rest of the desk reports, but they answer what
is coming rather than what happened, and they are the two a cashier opens every
Monday.
"""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import as_of_option, customer_option
from demurly.cli.render import emit, filters, table
from demurly.domain import held as held_report
from demurly.domain import reporting
from demurly.domain.money import parse_cents


@click.command("cashflow")
@as_of_option
@customer_option
@click.option("--weeks", default=8, show_default=True, type=int, help="How many weeks to plan.")
@click.option(
    "--promises", "with_promises", is_flag=True, help="Also show money promised for each week."
)
@click.option(
    "--plans",
    "with_plans",
    is_flag=True,
    help="Put the parts of a plan in the weeks they are due, not the invoice's week.",
)
@click.option(
    "--cheques",
    "with_cheques",
    is_flag=True,
    help="Also show the paper in the drawer due each week, and what is left to collect.",
)
@click.pass_obj
def report_cashflow(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    weeks: int,
    with_promises: bool,
    with_plans: bool,
    with_cheques: bool,
) -> None:
    """Money falling due, week by week, starting with what is already late."""
    from demurly.domain.cashflow import cashflow

    payload = cashflow(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        weeks=weeks,
        customer_code=customer_code,
        with_promises=with_promises,
        with_plans=with_plans,
        with_cheques=with_cheques,
    )
    columns = ["week_start", "invoices", "amount"]
    if with_plans:
        columns.append("planned")
    if with_cheques:
        columns.extend(["cheques", "net"])
    if with_promises:
        columns.append("promised")
    text = table(payload["weeks_rows"], columns)
    text += f"\ntotal\t{payload['total']}"
    if with_plans:
        text += f"\nplanned\t{payload['planned']}"
    if with_cheques:
        text += f"\ncheques\t{payload['cheques']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("held")
@as_of_option
@customer_option
@click.option("--min-days", "min_days", default=0, show_default=True, help="Only older disputes.")
@click.option(
    "--min-amount", "min_amount", default="0.00", show_default=True, help="Only bigger ones."
)
@click.option("--since", "since", default=None, help="Only disputes opened on or after this date.")
@click.option("--top", "top", default=None, type=int, help="Only the largest N disputes.")
@click.pass_obj
def report_held(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    min_days: int,
    min_amount: str,
    since: str | None,
    top: int | None,
) -> None:
    """Money open disputes are keeping off the ledger, per customer."""
    payload = held_report.held(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        customer_code=customer_code,
        min_days=min_days,
        min_amount_cents=parse_cents(min_amount, field="min_amount"),
        since=since,
        top=top,
    )
    text = table(payload["customers"], ["customer", "disputes", "amount", "oldest_days"])
    text += "\n" + table(payload["buckets"], ["bucket", "disputes", "amount"])
    text += "\n" + table(payload["kinds"], ["charge_kind", "disputes", "amount"])
    text += "\n" + table(
        payload["disputes"], ["id", "container", "customer", "charge_kind", "days_open", "amount"]
    )
    text += f"\nheld\t{payload['held']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("accrual")
@as_of_option
@customer_option
@click.option(
    "--kind",
    "kind",
    default=None,
    type=click.Choice(("demurrage", "detention")),
    help="One clock kind only.",
)
@click.option(
    "--min-amount", "min_amount", default="0.00", show_default=True, help="Only bigger accruals."
)
@click.option(
    "--by-customer",
    "by_customer",
    is_flag=True,
    help="Roll the accrual up per account instead of listing the equipment.",
)
@click.option(
    "--by-type",
    "by_type",
    is_flag=True,
    help="Roll the accrual up per container type.",
)
@click.option(
    "--by-booking",
    "by_booking",
    is_flag=True,
    help="Roll the accrual up per booking.",
)
@click.option(
    "--by-carrier",
    "by_carrier",
    is_flag=True,
    help="Roll the accrual up per carrier, whose free time set the clock going.",
)
@click.option(
    "--min-days", "min_days", default=0, show_default=True, help="Only clocks open this long."
)
@click.pass_obj
def report_accrual(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    kind: str | None,
    min_amount: str,
    by_customer: bool,
    by_type: bool,
    by_booking: bool,
    by_carrier: bool,
    min_days: int,
) -> None:
    """What the equipment still out is costing if it came back today."""
    from demurly.domain.accrual import accrual

    payload = accrual(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        customer_code=customer_code,
        min_amount_cents=parse_cents(min_amount, field="min_amount"),
        min_days=min_days,
        kind=kind,
    )
    if by_carrier:
        text = table(payload["by_carrier"], ["carrier", "containers", "accrued", "oldest_days"])
    elif by_booking:
        text = table(payload["by_booking"], ["booking", "customer", "containers", "accrued"])
    elif by_type:
        text = table(payload["by_container_type"], ["container_type", "containers", "accrued"])
    elif by_customer:
        text = table(payload["by_customer"], ["customer", "containers", "accrued", "oldest_days"])
    else:
        text = table(
            payload["clocks"],
            [
                "container",
                "customer",
                "charge_kind",
                "opened_on",
                "days_open",
                "billable_days",
                "accrued",
                "average_daily",
            ],
        )
    text += f"\naccrued\t{payload['accrued']}"
    text += f"\ndemurrage\t{payload['demurrage']}"
    text += f"\ndetention\t{payload['detention']}"
    text += f"\nunpriced\t{payload['unpriced_count']}"
    emit(payload, as_json=runtime.as_json, text=text)


COMMANDS: tuple[click.Command, ...] = (report_accrual, report_cashflow, report_held)
