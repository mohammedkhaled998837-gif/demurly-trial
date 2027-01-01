"""Commands that adjust an invoice already issued.

A credit note, a write-off and their withdrawals are their own family: they say
the document was wrong or that the money will not arrive, and each one has to be
recorded rather than deleted. They attach to the same `invoice` group.
"""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import amount_reason_actor_options, reversal_options
from demurly.cli.render import emit
from demurly.domain.invoice_adjustments import (
    credit_invoice,
    reverse_credit_note,
    reverse_write_off,
    write_off_invoice,
)
from demurly.domain.money import format_cents


@click.command("credit")
@click.option("--number", required=True)
@click.option("--issued", "issued_on", required=True)
@amount_reason_actor_options
@click.option("--again", is_flag=True, help="A second note with the same day, amount and reason.")
@click.pass_obj
def invoice_credit(
    runtime: Runtime,
    number: str,
    issued_on: str,
    amount: str,
    reason: str,
    actor: str,
    again: bool,
) -> None:
    """Raise a credit note against an invoice."""
    view = credit_invoice(
        runtime.open(),
        actor=actor,
        number=number,
        issued_on=issued_on,
        amount=amount,
        reason=reason,
        again=again,
    )
    text = (
        f"invoice\t{view['invoice']['number']}\t{view['invoice']['status']}"
        f"\npaid\t{format_cents(view['paid_cents'])}"
        f"\ncredited\t{format_cents(view['credited_cents'])}"
        f"\noutstanding\t{format_cents(view['outstanding_cents'])}"
    )
    emit(view, as_json=runtime.as_json, text=text)


@click.command("write-off")
@click.option("--number", required=True)
@click.option("--written-on", "written_on", required=True)
@amount_reason_actor_options
@click.pass_obj
def invoice_write_off(
    runtime: Runtime, number: str, written_on: str, amount: str, reason: str, actor: str
) -> None:
    """Give up collecting part of an invoice, with the reason recorded."""
    view = write_off_invoice(
        runtime.open(),
        actor=actor,
        number=number,
        written_on=written_on,
        amount=amount,
        reason=reason,
    )
    text = (
        f"invoice\t{view['invoice']['number']}\t{view['invoice']['status']}"
        f"\nwritten_off\t{format_cents(view['written_off_cents'])}"
        f"\noutstanding\t{format_cents(view['outstanding_cents'])}"
    )
    emit(view, as_json=runtime.as_json, text=text)


@click.command("reverse-credit")
@click.option("--number", required=True)
@reversal_options
@click.pass_obj
def invoice_reverse_credit(
    runtime: Runtime, number: str, reversed_on: str, reason: str, actor: str
) -> None:
    """Withdraw the newest credit note on an invoice."""
    view = reverse_credit_note(
        runtime.open(),
        actor=actor,
        number=number,
        reversed_on=reversed_on,
        reason=reason,
    )
    text = (
        f"invoice\t{view['invoice']['number']}\t{view['invoice']['status']}"
        f"\ncredited\t{format_cents(view['credited_cents'])}"
        f"\noutstanding\t{format_cents(view['outstanding_cents'])}"
    )
    emit(view, as_json=runtime.as_json, text=text)


@click.command("reverse-write-off")
@click.option("--number", required=True)
@reversal_options
@click.pass_obj
def invoice_reverse_write_off(
    runtime: Runtime, number: str, reversed_on: str, reason: str, actor: str
) -> None:
    """Withdraw the newest write-off on an invoice."""
    view = reverse_write_off(
        runtime.open(),
        actor=actor,
        number=number,
        reversed_on=reversed_on,
        reason=reason,
    )
    text = (
        f"invoice\t{view['invoice']['number']}\t{view['invoice']['status']}"
        f"\nwritten_off\t{format_cents(view['written_off_cents'])}"
        f"\noutstanding\t{format_cents(view['outstanding_cents'])}"
    )
    emit(view, as_json=runtime.as_json, text=text)


COMMANDS = (
    invoice_credit,
    invoice_write_off,
    invoice_reverse_credit,
    invoice_reverse_write_off,
)
