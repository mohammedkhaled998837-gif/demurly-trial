"""Reporting commands: ageing, unbilled work, revenue, disputes and operations."""

from __future__ import annotations

import click

from demurly.cli.credit_report_cmds import COMMANDS as CREDIT_COMMANDS
from demurly.cli.desk_adjustment_report_cmds import COMMANDS as ADJUSTMENT_COMMANDS
from demurly.cli.desk_collection_report_cmds import COMMANDS as COLLECTION_COMMANDS
from demurly.cli.desk_control_report_cmds import COMMANDS as CONTROL_COMMANDS
from demurly.cli.desk_forecast_cmds import COMMANDS as FORECAST_COMMANDS
from demurly.cli.desk_money_report_cmds import COMMANDS as MONEY_COMMANDS
from demurly.cli.desk_report_cmds import COMMANDS as DESK_COMMANDS
from demurly.cli.desk_settlement_report_cmds import COMMANDS as SETTLEMENT_COMMANDS
from demurly.cli.desk_stop_report_cmds import COMMANDS as STOP_COMMANDS
from demurly.cli.desk_tariff_report_cmds import COMMANDS as TARIFF_COMMANDS
from demurly.cli.desk_worklist_report_cmds import COMMANDS as WORKLIST_COMMANDS
from demurly.cli.finance_report_cmds import COMMANDS as FINANCE_COMMANDS
from demurly.cli.main import Runtime
from demurly.cli.operations_report_cmds import COMMANDS as OPERATIONS_COMMANDS
from demurly.cli.options import as_of_option, customer_option
from demurly.cli.register_report_cmds import COMMANDS as REGISTER_COMMANDS
from demurly.cli.render import emit, filters, table, unused_lines
from demurly.domain import credit_reporting, receivables, reporting
from demurly.domain.money import format_cents, parse_cents
from demurly.domain.statement import statement as customer_statement
from demurly.store import audit


def register(group: click.Group) -> None:
    """Attach the reporting commands, and the two an accountant asks for."""
    group.add_command(report_group)
    for command in FINANCE_COMMANDS:
        report_group.add_command(command)
    for command in (
        *DESK_COMMANDS,
        *MONEY_COMMANDS,
        *ADJUSTMENT_COMMANDS,
        *COLLECTION_COMMANDS,
        *WORKLIST_COMMANDS,
        *SETTLEMENT_COMMANDS,
        *CONTROL_COMMANDS,
        *STOP_COMMANDS,
        *TARIFF_COMMANDS,
        *FORECAST_COMMANDS,
        *CREDIT_COMMANDS,
        *OPERATIONS_COMMANDS,
        *REGISTER_COMMANDS,
    ):
        report_group.add_command(command)
    group.add_command(statement)
    group.add_command(audit_group)


@click.group("report")
def report_group() -> None:
    """Operational and financial reports."""


@report_group.command("ageing")
@as_of_option
@click.option(
    "--buckets",
    "buckets",
    default="30,60,90",
    help="Comma-separated day boundaries, e.g. 15,45,90.",
)
@customer_option
@click.option(
    "--min-amount", "min_amount", default="0.00", show_default=True, help="Only bigger accounts."
)
@click.option(
    "--by-segment",
    "by_segment",
    is_flag=True,
    help="Roll the buckets up by customer segment instead of by account.",
)
@click.pass_obj
def report_ageing(
    runtime: Runtime,
    as_of: str | None,
    buckets: str,
    customer_code: str | None,
    min_amount: str,
    by_segment: bool,
) -> None:
    """Outstanding money bucketed by days past due."""
    boundaries = _parse_boundaries(buckets)
    payload = receivables.ageing(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        boundaries=boundaries,
        customer_code=customer_code,
        min_amount_cents=parse_cents(min_amount, field="min_amount"),
    )
    if by_segment:
        text = table(payload["segments"], ["segment", *payload["buckets"], "total"])
    else:
        text = table(payload["customers"], ["customer_code", *payload["buckets"], "total"])
    text += "\n" + table(
        payload["provision"]["buckets"], ["bucket", "rate_pct", "balance", "provision"]
    )
    text += f"\nprovision\t{payload['provision']['provision']}"
    emit(payload, as_json=runtime.as_json, text=text)


def _parse_boundaries(raw: str) -> tuple[int, ...]:
    """Read the ageing boundaries a desk asked for, refusing anything unusable."""
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    try:
        return tuple(int(part) for part in parts)
    except ValueError as exc:
        raise click.UsageError(f"--buckets takes whole days, got {raw!r}") from exc


@report_group.command("overdue")
@as_of_option
@customer_option
@click.option("--min-days", "min_days", default=0, show_default=True, help="Only later ones.")
@click.option(
    "--min-amount", "min_amount", default="0.00", show_default=True, help="Only bigger ones."
)
@click.option(
    "--by-segment", "by_segment", is_flag=True, help="Roll the overdue money up by segment."
)
@click.pass_obj
def report_overdue(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    min_days: int,
    min_amount: str,
    by_segment: bool,
) -> None:
    """Invoices past their due date with money still outstanding."""
    payload = reporting.overdue(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        customer_code=customer_code,
        min_days=min_days,
        min_amount_cents=parse_cents(min_amount, field="min_amount"),
    )
    if by_segment:
        text = table(payload["by_segment"], ["segment", "outstanding"])
    else:
        text = table(
            payload["invoices"],
            ["number", "customer_code", "due_on", "total", "paid", "outstanding", "days_late"],
        )
    text += f"\noutstanding\t{format_cents(payload['outstanding_cents'])}"
    text += unused_lines(payload)
    emit(payload, as_json=runtime.as_json, text=text)
    if payload["invoices"]:
        raise SystemExit(1)


@report_group.command("exposure")
@customer_option
@click.option("--over-limit", "over_limit_only", is_flag=True, help="Only those past the limit.")
@click.option(
    "--by-segment",
    "by_segment",
    is_flag=True,
    help="Roll the exposure up by segment, with the headroom left in each.",
)
@click.pass_obj
def report_exposure(
    runtime: Runtime,
    customer_code: str | None,
    over_limit_only: bool,
    by_segment: bool,
) -> None:
    """What each customer owes against the credit limit they were given."""
    payload = credit_reporting.exposure(
        runtime.open(), customer_code=customer_code, over_limit_only=over_limit_only
    )
    if by_segment:
        text = table(
            payload["segments"],
            ["segment", "outstanding", "credit_limit", "headroom", "over_limit_accounts"],
        )
    else:
        text = table(
            payload["customers"],
            ["customer", "outstanding", "promised", "expected", "credit_limit", "over_limit"],
        )
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@report_group.command("write-offs")
@customer_option
@click.option("--from", "start_on", default=None, help="First write-off date of a window.")
@click.option("--to", "end_on", default=None, help="Last write-off date of a window.")
@click.option(
    "--by-segment",
    "by_segment",
    is_flag=True,
    help="Roll the money given up up by segment.",
)
@click.option(
    "--by-reason",
    "by_reason",
    is_flag=True,
    help="Group the money given up by why it was given up.",
)
@click.option(
    "--by-month",
    "by_month",
    is_flag=True,
    help="Show the money given up month by month.",
)
@click.option(
    "--by-actor",
    "by_actor",
    is_flag=True,
    help="Show who signed the money off.",
)
@click.pass_obj
def report_write_offs(
    runtime: Runtime,
    customer_code: str | None,
    start_on: str | None,
    end_on: str | None,
    by_segment: bool,
    by_reason: bool,
    by_month: bool,
    by_actor: bool,
) -> None:
    """Balances the desk has given up, with the reason on each one."""
    payload = credit_reporting.write_offs(
        runtime.open(), customer_code=customer_code, start_on=start_on, end_on=end_on
    )
    text = table(
        payload["write_offs"], ["invoice", "customer", "written_on", "amount", "reason", "actor"]
    )
    if by_actor:
        text += "\n" + table(payload["by_actor"], ["actor", "write_offs", "customers", "amount"])
    elif by_month:
        text += "\n" + table(payload["by_month"], ["month", "write_offs", "amount"])
    elif by_reason:
        text += "\n" + table(payload["by_reason"], ["reason", "write_offs", "customers", "amount"])
    elif by_segment:
        text += "\n" + table(payload["by_segment"], ["segment", "amount"])
    else:
        text += "\n" + table(payload["by_customer"], ["customer", "write_offs", "amount"])
    text += f"\ntotal\t{payload['total']}"
    emit(payload, as_json=runtime.as_json, text=text)


@report_group.command("metrics")
@click.pass_obj
def report_metrics(runtime: Runtime) -> None:
    """Operational counters in the Prometheus text exposition format."""
    values = reporting.metrics(runtime.open())
    if runtime.as_json:
        emit(values, as_json=True)
        return
    click.echo(reporting.prometheus_text(values), nl=False)


@report_group.command("monthly")
@click.option("--month", required=True, help="Calendar month as YYYY-MM.")
@click.option("--compare", is_flag=True, help="Add the change from the month before.")
@click.pass_obj
def report_monthly(runtime: Runtime, month: str, compare: bool) -> None:
    """One month-end pack: periods, invoices, disputes and overdue money."""
    payload = reporting.monthly_pack(runtime.open(), month=month, compare=compare)
    text = table(payload["periods"], ["charge_kind", "periods", "billable_days", "amount"])
    text += (
        f"\ninvoices\t{payload['invoices']['count']}\t{payload['invoices']['total']}"
        f"\ndisputes\t{payload['disputes']['count']}\t{payload['disputes']['waived']}"
        f"\nheld\t{payload['held']['disputes']}\t{payload['held']['amount']}"
        f"\ndso\t{payload['dso']['dso_days']}"
        f"\nprovision\t{payload['provision']['provision']}"
        f"\npromised\t{payload['promises']['promised']}\t{payload['promises']['standing']}"
        f"\noverdue\t{payload['overdue']['invoices']}\t{payload['overdue']['outstanding']}"
        f"\nvat_output\t{payload['vat_output']}"
    )
    if payload["movements"]:
        text += "\n" + table(
            payload["movements"], ["day", "customer", "event", "invoice", "amount", "vat"]
        )
    if compare:
        change = payload["change"]
        text += (
            f"\nagainst\t{payload['previous_month']}"
            f"\ninvoiced_change\t{format_cents(change['invoiced_cents'])}"
            f"\nwaived_change\t{format_cents(change['waived_cents'])}"
            f"\noutstanding_change\t{format_cents(change['outstanding_cents'])}"
            f"\nheld_change\t{format_cents(change['held_cents'])}"
            f"\ndso_change\t{change['dso_days']}"
            f"\nprovision_change\t{format_cents(change['provision_cents'])}"
            f"\nvat_change\t{format_cents(change['vat_output_cents'])}"
            f"\nbillable_days_change\t{change['billable_days']}"
        )
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("statement")
@click.option("--customer", "customer_code", required=True)
@as_of_option
@click.option("--from", "start_on", default=None, help="First issue date of a window.")
@click.option("--to", "end_on", default=None, help="Last issue date of a window.")
@click.pass_obj
def statement(
    runtime: Runtime,
    customer_code: str,
    as_of: str | None,
    start_on: str | None,
    end_on: str | None,
) -> None:
    """One customer's invoices with days past due, or a window of them."""
    payload = customer_statement(
        runtime.open(),
        customer_code=customer_code,
        as_of=as_of or end_on or reporting.today().isoformat(),
        start_on=start_on,
        end_on=end_on,
    )
    text = table(
        payload["invoices"],
        ["number", "issued_on", "due_on", "net", "vat", "total", "paid", "outstanding"],
    )
    if payload["window"]:
        text += "\n" + table(payload["movements"], ["day", "event", "invoice", "amount", "vat"])
    text += f"\noutstanding\t{format_cents(payload['outstanding_cents'])}"
    text += f"\ncredit_held\t{payload['credit']}"
    text += f"\ndisputed\t{payload['disputed_periods']}\t{payload['disputed']}"
    text += f"\npromised\t{payload['promised']}"
    text += "\n" + table(payload["ageing"], ["bucket", "amount"])
    text += f"\nprovision\t{payload['provision']}"
    if payload["segment"]:
        text += f"\nsegment\t{payload['segment']}\t{payload['policy_terms'] or 'no policy'}"
    if payload["held_account"]:
        text += f"\nheld_account\t{payload['hold_since']}\t{payload['hold_reason']}"
    if payload["promises"]:
        text += "\n" + table(payload["promises"], ["invoice", "promised_on", "amount", "days_left"])
    if payload["cheques"]:
        text += "\ncheques_held\t" + payload["cheques_held"]
        text += "\n" + table(payload["cheques"], ["reference", "bank", "due_on", "amount"])
    if payload["plans"]:
        text += "\non_plan\t" + payload["on_plan"]
        text += "\n" + table(
            payload["plans"],
            ["plan_id", "invoice", "total", "paid", "overdue", "next_due", "parts_left"],
        )
    emit(payload, as_json=runtime.as_json, text=text)


@click.group("audit")
def audit_group() -> None:
    """The audit trail."""


@audit_group.command("list")
@click.option("--limit", default=50, type=int)
@click.pass_obj
def audit_list(runtime: Runtime, limit: int) -> None:
    """The newest audit entries across the ledger."""
    rows = audit.recent(runtime.open().connection, limit=limit)
    emit(
        rows,
        as_json=runtime.as_json,
        text=table(rows, ["id", "ts", "actor", "action", "entity", "entity_id"]),
    )
