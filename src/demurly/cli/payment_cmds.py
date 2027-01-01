"""Commands for receipts: recording money, reversing it, applying held credit."""

from __future__ import annotations

from typing import Any

import click

from demurly.cli.main import Runtime
from demurly.cli.options import customer_option, reversal_options
from demurly.cli.render import emit, table
from demurly.domain.credits import apply_credit, settle_account, settle_every_account
from demurly.domain.money import format_cents, parse_cents
from demurly.domain.payment_view import payment_view
from demurly.domain.payments import record_payment, reverse_payment
from demurly.specs.enums import PaymentMethod
from demurly.store import receipts


def register(group: click.Group) -> None:
    """Attach the payment commands to the root group."""
    group.add_command(payment_group)


@click.group("payment")
def payment_group() -> None:
    """Money received from customers."""


@payment_group.command("record")
@click.option("--customer", "customer_code", required=True)
@click.option("--received", "received_on", required=True)
@click.option("--amount", required=True)
@click.option("--method", required=True, type=click.Choice([item.value for item in PaymentMethod]))
@click.option("--reference", required=True)
@click.option(
    "--invoice",
    "invoice_number",
    default=None,
    help="Allocate this invoice first, then the rest oldest due first.",
)
@click.option(
    "--allow-credit",
    is_flag=True,
    help="Accept money beyond what is owed and hold the rest on account.",
)
@click.option("--actor", required=True)
@click.pass_obj
def payment_record(
    runtime: Runtime,
    customer_code: str,
    received_on: str,
    amount: str,
    method: str,
    reference: str,
    invoice_number: str | None,
    allow_credit: bool,
    actor: str,
) -> None:
    """Record a payment and allocate it oldest due first, or to a named invoice first."""
    result = record_payment(
        runtime.open(),
        actor=actor,
        customer_code=customer_code,
        received_on=received_on,
        amount=amount,
        method=PaymentMethod.parse(method, field="method"),
        reference=reference,
        invoice_number=invoice_number,
        allow_credit=allow_credit,
    )
    allocations = result["allocations"]
    emit(
        result,
        as_json=runtime.as_json,
        text=table(allocations, ["invoice", "amount_cents"])
        + f"\nunallocated\t{format_cents(int(result['unallocated_cents']))}",
    )


@payment_group.command("reverse")
@click.option("--id", "payment_id", required=True, type=int)
@reversal_options
@click.pass_obj
def payment_reverse(
    runtime: Runtime, payment_id: int, reversed_on: str, reason: str, actor: str
) -> None:
    """Mark a receipt as returned and put its invoices back in the open."""
    result = reverse_payment(
        runtime.open(), actor=actor, payment_id=payment_id, reversed_on=reversed_on, reason=reason
    )
    released = ", ".join(result["released_invoices"]) or "none"
    text = f"payment\t{payment_id}\treversed\nreleased\t{released}"
    if result["cheque_returned"] is not None:
        text += f"\ncheque\t{result['cheque_returned']}\tbounced"
    emit(
        result,
        as_json=runtime.as_json,
        text=text,
    )


@payment_group.command("unapply")
@click.option("--id", "payment_id", required=True, type=int, help="The receipt.")
@click.option("--invoice", "invoice_number", required=True, help="The invoice it should come off.")
@click.option("--reason", required=True, help="Why the money was on the wrong bill.")
@click.option("--actor", required=True)
@click.pass_obj
def payment_unapply(
    runtime: Runtime, payment_id: int, invoice_number: str, reason: str, actor: str
) -> None:
    """Take one receipt off one invoice, leaving the money where it is."""
    from demurly.domain.payments import unapply_payment

    result = unapply_payment(
        runtime.open(),
        actor=actor,
        payment_id=payment_id,
        invoice_number=invoice_number,
        reason=reason,
    )
    text = f"payment\t{payment_id}\nreleased\t{result['invoice']} {result['amount']}"
    text += f"\nunapplied\t{format_cents(int(result['remaining_unapplied_cents']))}"
    emit(result, as_json=runtime.as_json, text=text)


@payment_group.command("apply")
@click.option("--id", "payment_id", required=True, type=int)
@click.option(
    "--invoice",
    "invoice_number",
    default=None,
    help="Name the invoice; omit to pay the oldest open one.",
)
@click.option("--amount", default=None, help="Defaults to the whole credit held.")
@click.option("--actor", required=True)
@click.pass_obj
def payment_apply(
    runtime: Runtime,
    payment_id: int,
    invoice_number: str | None,
    amount: str | None,
    actor: str,
) -> None:
    """Apply a receipt sitting on account to an open invoice, or to the oldest one."""
    result = apply_credit(
        runtime.open(),
        actor=actor,
        payment_id=payment_id,
        invoice_number=invoice_number,
        amount=amount,
    )
    emit(
        result,
        as_json=runtime.as_json,
        text=f"applied\t{format_cents(int(result['applied_cents']))}"
        f"\nleft\t{format_cents(int(result['left_cents']))}",
    )


@payment_group.command("settle")
@customer_option
@click.option("--all", "every_account", is_flag=True, help="Sweep every active customer.")
@click.option("--actor", required=True)
@click.option("--dry-run", "dry_run", is_flag=True, help="Show the plan without writing it.")
@click.pass_obj
def payment_settle(
    runtime: Runtime,
    customer_code: str | None,
    every_account: bool,
    actor: str,
    dry_run: bool,
) -> None:
    """Put every credit a customer holds against their open invoices."""
    if every_account and customer_code is not None:
        raise click.UsageError("name a customer or sweep every account, not both")
    if not every_account and customer_code is None:
        raise click.UsageError("name a customer with --customer, or sweep with --all")
    if every_account:
        outcome = settle_every_account(runtime.open(), actor=actor, dry_run=dry_run)
        text = (
            table(outcome["customers"], ["customer", "allocations", "applied", "left"])
            + f"\napplied\t{outcome['applied']}"
        )
        emit(outcome, as_json=runtime.as_json, text=text)
        return
    outcome = settle_account(
        runtime.open(), actor=actor, customer_code=str(customer_code), dry_run=dry_run
    )
    text = (
        table(outcome["allocations"], ["payment", "invoice", "amount"])
        + f"\napplied\t{outcome['applied']}\nleft\t{outcome['left']}"
    )
    emit(outcome, as_json=runtime.as_json, text=text)


@payment_group.command("show")
@click.option("--id", "payment_id", required=True, type=int)
@click.pass_obj
def payment_show(runtime: Runtime, payment_id: int) -> None:
    """One receipt: what arrived, where it went, and what is still on account."""
    view = payment_view(runtime.open(), payment_id)
    emit(view, as_json=runtime.as_json, text=_receipt_text(view))


def _receipt_text(view: dict[str, Any]) -> str:
    """The receipt as a clerk reads it: header, figures, allocations, reversal."""
    payment = view["payment"]
    text = (
        f"payment\t{payment['id']}\t{payment['customer_code']}"
        f"\t{payment['received_on']}\t{payment['amount']}"
        f"\nallocated\t{view['allocated']}\nremaining\t{view['remaining']}"
        f"\navailable\t{view['available']}"
    )
    if view["reversed_on"] is not None:
        text += f"\nreversed\t{view['reversed_on']}\t{view['reversal_reason']}"
    if view["allocations"]:
        text += "\n" + table(view["allocations"], ["invoice", "amount"])
    return text


@payment_group.command("list")
@click.option("--customer", "customer_code", default=None)
@click.option(
    "--unapplied", "unapplied_only", is_flag=True, help="Only receipts still holding money."
)
@click.option("--reversed", "reversed_only", is_flag=True, help="Only receipts that bounced.")
@click.option(
    "--min-amount", "min_amount", default="0.00", show_default=True, help="Only bigger ones."
)
@click.pass_obj
def payment_list(
    runtime: Runtime,
    customer_code: str | None,
    unapplied_only: bool,
    reversed_only: bool,
    min_amount: str,
) -> None:
    """List payments, the ones still holding money, or the ones that bounced."""
    rows = receipts.list_payments(
        runtime.open().connection,
        customer_code=customer_code,
        unapplied_only=unapplied_only,
        reversed_only=reversed_only,
    )
    floor = parse_cents(min_amount, field="min_amount")
    rows = [row for row in rows if int(row["amount_cents"]) >= floor]
    for row in rows:
        row["amount"] = format_cents(int(row["amount_cents"]))
    emit(
        rows,
        as_json=runtime.as_json,
        text=table(rows, ["id", "customer_code", "received_on", "amount", "method", "reference"]),
    )
