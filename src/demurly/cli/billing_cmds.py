"""Commands for disputes, invoices and payments."""

from __future__ import annotations

import click

from demurly.cli.invoice_adjustment_cmds import COMMANDS as ADJUSTMENT_COMMANDS
from demurly.cli.invoice_ledger_cmds import COMMANDS as LEDGER_COMMANDS
from demurly.cli.main import Runtime
from demurly.cli.render import emit, table
from demurly.domain.invoice_run import invoice_run
from demurly.domain.invoices import create_invoice, preview_invoice
from demurly.domain.money import format_cents, parse_basis_points


def register(group: click.Group) -> None:
    """Attach the invoice commands, and the adjustments that hang off them."""
    group.add_command(invoice_group)
    for command in ADJUSTMENT_COMMANDS:
        invoice_group.add_command(command)
    for command in LEDGER_COMMANDS:
        invoice_group.add_command(command)


@click.group("invoice")
def invoice_group() -> None:
    """Invoices built from closed charge periods."""


def _another_day(issued_on: str, asked_on: str, number: str) -> str:
    """The line that tells the desk a replacement carries another day than the one typed."""
    if issued_on == asked_on:
        return ""
    return (
        f"\n{number} issued {issued_on} instead of {asked_on}: it replaces "
        "an invoice voided after the day you typed."
    )


@invoice_group.command("create")
@click.option("--customer", "customer_code", required=True)
@click.option("--issued", "issued_on", required=True)
@click.option("--number", default=None)
@click.option(
    "--period",
    "period_ids",
    multiple=True,
    type=int,
    help="Bill only these charge periods; repeatable.",
)
@click.option(
    "--accept-time-barred",
    is_flag=True,
    help="Raise the invoice even though the claim window has closed.",
)
@click.option("--time-bar-reason", default="", help="Why the barred claim is raised anyway.")
@click.option(
    "--allow-held",
    is_flag=True,
    help="Raise the invoice even though the customer is on credit hold.",
)
@click.option("--hold-reason", default="", help="Why a stopped account is billed anyway.")
@click.option("--actor", required=True)
@click.pass_obj
def invoice_create(
    runtime: Runtime,
    customer_code: str,
    issued_on: str,
    number: str | None,
    period_ids: tuple[int, ...],
    accept_time_barred: bool,
    time_bar_reason: str,
    allow_held: bool,
    hold_reason: str,
    actor: str,
) -> None:
    """Bill the unbilled periods of a customer, all or a chosen set."""
    outcome = create_invoice(
        runtime.open(),
        actor=actor,
        customer_code=customer_code,
        issued_on=issued_on,
        number=number,
        period_ids=tuple(period_ids),
        accept_time_barred=accept_time_barred,
        time_bar_reason=time_bar_reason,
        allow_held=allow_held,
        hold_reason=hold_reason,
    )
    payload = outcome.as_dict()
    emit(
        payload,
        as_json=runtime.as_json,
        text=f"{payload['number']}\t{payload['customer']}\tissued {payload['issued_on']}\t"
        f"due {payload['due_on']}\tsubtotal {payload['subtotal']}\tdiscount {payload['discount']}\t"
        f"total {payload['total']}\tlines {payload['lines']}"
        + _another_day(payload["issued_on"], payload["asked_on"], payload["number"]),
    )


@invoice_group.command("preview")
@click.option("--customer", "customer_code", required=True)
@click.option("--issued", "issued_on", required=True)
@click.pass_obj
def invoice_preview(runtime: Runtime, customer_code: str, issued_on: str) -> None:
    """Show what an invoice would contain, writing nothing."""
    preview = preview_invoice(runtime.open(), customer_code=customer_code, issued_on=issued_on)
    payload = preview.as_dict()
    text = table(preview.lines, ["description", "quantity_days", "unit_cents", "amount_cents"])
    text += (
        f"\nsubtotal\t{payload['subtotal']}\ndiscount\t{payload['discount']}"
        f"\ntotal\t{payload['total']}\ndue\t{payload['due_on']}"
    )
    emit(payload, as_json=runtime.as_json, text=text)


@invoice_group.command("run")
@click.option("--issued", "issued_on", required=True)
@click.option("--customer", "customer_code", default=None)
@click.option(
    "--interest",
    "bill_interest",
    is_flag=True,
    help="Also bill the interest accrued to the issued date, at each contract's rate.",
)
@click.option(
    "--interest-rate",
    "interest_rate",
    default=None,
    help="Bill the interest at this rate instead of the contract's.",
)
@click.option("--actor", required=True)
@click.pass_obj
def invoice_run_command(
    runtime: Runtime,
    issued_on: str,
    customer_code: str | None,
    bill_interest: bool,
    interest_rate: str | None,
    actor: str,
) -> None:
    """Invoice every customer with billable periods, reporting the ones refused."""
    payload = invoice_run(
        runtime.open(),
        actor=actor,
        issued_on=issued_on,
        customer_code=customer_code,
        interest_rate_bp=None
        if interest_rate is None
        else parse_basis_points(interest_rate, field="rate"),
        bill_interest=bill_interest,
    )
    lines = [f"raised\t{len(payload['raised'])}\t{format_cents(payload['total_cents'])}"]
    lines[0] += "".join(
        _another_day(item["issued_on"], payload["issued_on"], item["number"])
        for item in payload["raised"]
    )
    for item in payload["refused"]:
        lines.append(f"refused\t{item['customer']}\t{item['code']}\t{item['detail']}")
    if "interest" in payload:
        lines.append(f"interest\t{payload['interest']['total_interest']}")
    emit(payload, as_json=runtime.as_json, text="\n".join(lines))
