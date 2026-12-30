"""The worklist reports: what is unpriced, mixed, stalled and out of limit.

Attached to the report group at import time."""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import as_of_option, customer_option
from demurly.cli.render import emit, filters, table
from demurly.domain.money import parse_cents


@click.command("container-status-mix")
@click.pass_obj
def report_container_status_mix(runtime: Runtime) -> None:
    """Where the fleet is standing right now."""
    from demurly.domain.container_status_mix import container_status_mix

    payload = container_status_mix(runtime.open())
    text = table(payload["states"], ["status", "containers", "share"])
    text += f"\nstates\t{payload['count']}\tcontainers {payload['containers']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("move-kind-mix")
@click.pass_obj
def report_move_kind_mix(runtime: Runtime) -> None:
    """What the gate actually did, read by the kind of move."""
    from demurly.domain.move_kind_mix import move_kind_mix

    payload = move_kind_mix(runtime.open())
    text = table(
        payload["kinds"],
        ["kind", "moves", "containers", "share", "first_on", "last_on"],
    )
    text += f"\nkinds\t{payload['count']}\tmoves {payload['moves']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("plan-size-mix")
@click.pass_obj
def report_plan_size_mix(runtime: Runtime) -> None:
    """How the payment plans are cut up."""
    from demurly.domain.plan_size_mix import plan_size_mix

    payload = plan_size_mix(runtime.open())
    text = table(payload["plans"], ["parts", "plans", "open", "amount"])
    text += f"\nplans\t{payload['total']}\topen {payload['open']}"
    text += f"\tamount {payload['amount']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("invoice-status-mix")
@click.option("--months", "months", default=6, show_default=True, help="How many months back.")
@click.pass_obj
def report_invoice_status_mix(runtime: Runtime, months: int) -> None:
    """What state the book is in, month by month."""
    from demurly.domain.invoice_status_mix import invoice_status_mix

    payload = invoice_status_mix(runtime.open(), months=max(months, 1))
    text = table(payload["rows"], ["month", "status", "invoices", "amount"])
    text += f"\ninvoices\t{payload['invoices']}\tamount {payload['amount']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("line-value")
@click.pass_obj
def report_line_value(runtime: Runtime) -> None:
    """What one line on a bill is worth, by account."""
    from demurly.domain.line_value import line_value

    payload = line_value(runtime.open())
    text = table(
        payload["accounts"],
        ["customer", "lines", "invoices", "amount", "per_line", "lines_per_invoice"],
    )
    text += f"\nlines\t{payload['lines']}\tamount {payload['amount']}"
    text += f"\tper line {payload['per_line']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("carrier-container-mix")
@click.pass_obj
def report_carrier_container_mix(runtime: Runtime) -> None:
    """Whose boxes the desk is actually holding."""
    from demurly.domain.carrier_container_mix import carrier_container_mix

    payload = carrier_container_mix(runtime.open())
    text = table(
        payload["pairs"],
        ["carrier", "container_type", "containers", "returned", "share"],
    )
    text += f"\ncarriers\t{len(payload['carriers'])}\tcontainers {payload['containers']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("invoice-terms-mix")
@click.pass_obj
def report_invoice_terms_mix(runtime: Runtime) -> None:
    """The terms the book is billed on, and the money each term carries."""
    from demurly.domain.invoice_terms_mix import invoice_terms_mix

    payload = invoice_terms_mix(runtime.open())
    text = table(payload["bands"], ["band", "accounts", "invoices", "amount", "share"])
    text += f"\naccounts\t{payload['accounts']}\tamount {payload['amount']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("unpriced")
@as_of_option
@customer_option
@click.option(
    "--stale-days", "stale_days", default=30, show_default=True, help="Days without a move."
)
@click.option("--by-carrier", "by_carrier", is_flag=True, help="Read the holes per carrier.")
@click.option("--by-month", "by_month", is_flag=True, help="Read the holes by the month returned.")
@click.pass_obj
def report_unpriced(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    stale_days: int,
    by_carrier: bool,
    by_month: bool,
) -> None:
    """Finished cycles nobody priced, and boxes nobody has moved in weeks."""
    from demurly.domain.reporting import today
    from demurly.domain.unpriced import unpriced

    payload = unpriced(
        runtime.open(),
        as_of=as_of or today().isoformat(),
        stale_days=stale_days,
        customer_code=customer_code,
    )
    if by_month:
        text = table(payload["by_month"], ["month", "unpriced"])
    elif by_carrier:
        text = table(payload["by_carrier"], ["carrier", "unpriced", "oldest_days"])
    else:
        text = table(
            payload["unpriced"], ["booking", "container", "customer", "returned_on", "days_since"]
        )
    text += "\n" + table(
        payload["stale"], ["booking", "container", "customer", "last_move_on", "days_quiet"]
    )
    text += f"\nunpriced\t{payload['unpriced_count']}\toldest {payload['oldest_unpriced_days']}d"
    text += f"\nstale\t{payload['stale_count']}\toldest {payload['oldest_stale_days']}d"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("charge-mix")
@click.option("--since", "since", default=None, help="Only invoices issued on or after this day.")
@customer_option
@click.option("--by-segment", "by_segment", is_flag=True, help="Read the mix per trade.")
@click.pass_obj
def report_charge_mix(
    runtime: Runtime, since: str | None, customer_code: str | None, by_segment: bool
) -> None:
    """Which clock earns: the billed money by charge kind, month by month."""
    from demurly.domain.charge_mix import charge_mix

    payload = charge_mix(runtime.open(), since=since, customer_code=customer_code)
    kinds = [str(kind) for kind in payload["kinds"]]
    if by_segment:
        text = table(payload["by_segment"], ["segment", "total", *kinds])
    else:
        text = table(payload["months"], ["month", "total", *kinds])
    text += "\n" + table(payload["by_kind"], ["kind", "amount", "share"])
    text += f"\ntotal\t{payload['total']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("stalled")
@as_of_option
@customer_option
@click.option(
    "--quiet-days", "quiet_days", default=60, show_default=True, help="Days of silence to count."
)
@click.option(
    "--min-amount", "min_amount", default="0.00", show_default=True, help="Only bigger ones."
)
@click.option("--by-month", "by_month", is_flag=True, help="Read the stalled bills by issue month.")
@click.option("--by-segment", "by_segment", is_flag=True, help="Read the stalled money per trade.")
@click.pass_obj
def report_stalled(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    quiet_days: int,
    min_amount: str,
    by_month: bool,
    by_segment: bool,
) -> None:
    """Part-paid invoices that took some money and then stopped."""
    from demurly.domain.reporting import today
    from demurly.domain.stalled import stalled_invoices

    payload = stalled_invoices(
        runtime.open(),
        as_of=as_of or today().isoformat(),
        quiet_days=quiet_days,
        customer_code=customer_code,
        min_amount_cents=parse_cents(min_amount, field="min_amount"),
    )
    text = table(
        payload["invoices"],
        ["invoice", "customer", "issued_on", "owed", "last_paid_on", "quiet_days", "paid_share"],
    )
    if by_segment:
        text += "\n" + table(payload["by_segment"], ["segment", "invoices", "owed", "quiet_days"])
    elif by_month:
        text += "\n" + table(payload["by_month"], ["month", "invoices", "owed"])
    else:
        text += "\n" + table(payload["by_customer"], ["customer", "invoices", "owed", "quiet_days"])
    text += f"\nstalled\t{payload['count']}\towed {payload['owed']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("worklist")
@as_of_option
@customer_option
@click.option("--within", "within", default=7, show_default=True, help="Days of paper to include.")
@click.option("--by-segment", "by_segment", is_flag=True, help="Read the day's work per trade.")
@click.pass_obj
def report_worklist(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    within: int,
    by_segment: bool,
) -> None:
    """The desk's day: what is due to be touched today, in one list."""
    from demurly.domain.reporting import today
    from demurly.domain.worklist import worklist

    payload = worklist(
        runtime.open(),
        as_of=as_of or today().isoformat(),
        within=within,
        customer_code=customer_code,
    )
    text = table(
        payload["items"],
        ["kind", "customer", "reference", "due_on", "due_in_days", "amount", "action"],
    )
    if by_segment:
        text += "\n" + table(payload["by_segment"], ["segment", "items", "late", "amount"])
    else:
        text += "\n" + table(payload["by_kind"], ["kind", "items", "late", "amount_cents"])
    text += f"\nitems\t{payload['count']}\tlate {payload['late']}\tamount {payload['amount']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("limit-history")
@click.option("--customer", "customer_code", default=None, help="Only one account's changes.")
@click.option("--limit", "limit", default=200, show_default=True, type=int, help="How far back.")
@click.option("--by-month", "by_month", is_flag=True, help="Read the changes month by month.")
@click.pass_obj
def report_limit_history(
    runtime: Runtime, customer_code: str | None, limit: int, by_month: bool
) -> None:
    """Every recorded credit-limit change, with who made it and why."""
    from demurly.domain.limit_changes import limit_history

    payload = limit_history(runtime.open(), customer_code=customer_code, limit=limit)
    if by_month:
        text = table(payload["by_month"], ["month", "changes", "raised", "lowered", "net"])
    else:
        text = table(
            payload["changes"], ["customer", "from", "to", "direction", "reason", "actor", "at"]
        )
    text += f"\nchanges\t{payload['count']}\tup {payload['raised']} down {payload['lowered']}"
    emit(payload, as_json=runtime.as_json, text=text)


COMMANDS: tuple[click.Command, ...] = (
    report_container_status_mix,
    report_move_kind_mix,
    report_plan_size_mix,
    report_invoice_status_mix,
    report_line_value,
    report_carrier_container_mix,
    report_invoice_terms_mix,
    report_unpriced,
    report_charge_mix,
    report_stalled,
    report_worklist,
    report_limit_history,
)
