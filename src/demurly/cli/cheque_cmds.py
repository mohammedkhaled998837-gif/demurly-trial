"""Cheques: the drawer, and what became of each piece of paper in it.

The register is a register: nothing here prices anything or moves an invoice. The
one exception is clearing, which puts the money into the ledger as a payment on
the day the bank said it landed, because a cheque that reads cleared while the
ledger never saw the money is the mistake this module exists to prevent.
"""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import actor_option, customer_option
from demurly.cli.render import emit, table
from demurly.domain.cheques import (
    bounce_cheque,
    cancel_cheque,
    cheque_register,
    clear_cheque,
    register_cheque,
    replace_cheque,
)
from demurly.domain.reporting import today


def register(group: click.Group) -> None:
    """Attach the cheque commands to the root group."""
    group.add_command(cheque_group)


@click.group("cheque")
def cheque_group() -> None:
    """Post-dated cheques: received, cleared, bounced or handed back."""


@cheque_group.command("add")
@click.option("--customer", "customer_code", required=True)
@click.option("--reference", required=True, help="The number printed on the cheque.")
@click.option("--amount", required=True)
@click.option("--due-on", "due_on", required=True, help="The day it can be presented.")
@click.option("--received-on", "received_on", default=None, help="The day it reached us.")
@click.option("--bank", default="", help="The bank named on the cheque.")
@click.option("--note", default="")
@actor_option
@click.pass_obj
def cheque_add(
    runtime: Runtime,
    customer_code: str,
    reference: str,
    amount: str,
    due_on: str,
    received_on: str | None,
    bank: str,
    note: str,
    actor: str,
) -> None:
    """Write a cheque into the drawer."""
    cheque = register_cheque(
        runtime.open(),
        actor=actor,
        customer_code=customer_code,
        received_on=received_on or today().isoformat(),
        due_on=due_on,
        amount=amount,
        reference=reference,
        bank=bank,
        note=note,
    )
    text = (
        f"cheque\t{cheque['id']}\ncustomer\t{cheque['customer']}\nreference\t{cheque['reference']}"
    )
    text += f"\namount\t{cheque['amount']}\ndue_on\t{cheque['due_on']}\nstatus\t{cheque['status']}"
    emit(cheque, as_json=runtime.as_json, text=text)


@cheque_group.command("clear")
@click.option("--id", "cheque_id", required=True, type=int)
@click.option("--on", "cleared_on", default=None, help="The day the bank cleared it.")
@click.option("--invoice", "invoice_number", default=None, help="The invoice the money settles.")
@click.option(
    "--amount", default=None, help="What actually arrived, when the bank took its commission."
)
@actor_option
@click.pass_obj
def cheque_clear(
    runtime: Runtime,
    cheque_id: int,
    cleared_on: str | None,
    invoice_number: str | None,
    amount: str | None,
    actor: str,
) -> None:
    """Record that a cheque cleared, and the money with it."""
    cheque = clear_cheque(
        runtime.open(),
        actor=actor,
        cheque_id=cheque_id,
        cleared_on=cleared_on or today().isoformat(),
        invoice_number=invoice_number,
        amount=amount,
    )
    text = f"cheque\t{cheque['id']}\nstatus\t{cheque['status']}\nsettled_on\t{cheque['settled_on']}"
    text += f"\namount\t{cheque['amount']}"
    if cheque["note"]:
        text += f"\nnote\t{cheque['note']}"
    emit(cheque, as_json=runtime.as_json, text=text)


@cheque_group.command("bounce")
@click.option("--id", "cheque_id", required=True, type=int)
@click.option("--reason", required=True, help="What the bank said.")
@click.option("--on", "bounced_on", default=None)
@actor_option
@click.pass_obj
def cheque_bounce(
    runtime: Runtime, cheque_id: int, reason: str, bounced_on: str | None, actor: str
) -> None:
    """Record that a cheque came back unpaid."""
    cheque = bounce_cheque(
        runtime.open(),
        actor=actor,
        cheque_id=cheque_id,
        bounced_on=bounced_on or today().isoformat(),
        reason=reason,
    )
    text = f"cheque\t{cheque['id']}\nstatus\t{cheque['status']}\nnote\t{cheque['note']}"
    emit(cheque, as_json=runtime.as_json, text=text)


@cheque_group.command("cancel")
@click.option("--id", "cheque_id", required=True, type=int)
@click.option("--reason", required=True)
@click.option("--on", "cancelled_on", default=None)
@actor_option
@click.pass_obj
def cheque_cancel(
    runtime: Runtime, cheque_id: int, reason: str, cancelled_on: str | None, actor: str
) -> None:
    """Record a cheque handed back to the customer."""
    cheque = cancel_cheque(
        runtime.open(),
        actor=actor,
        cheque_id=cheque_id,
        cancelled_on=cancelled_on or today().isoformat(),
        reason=reason,
    )
    text = f"cheque\t{cheque['id']}\nstatus\t{cheque['status']}\nnote\t{cheque['note']}"
    emit(cheque, as_json=runtime.as_json, text=text)


@cheque_group.command("redeposit")
@click.option("--id", "cheque_id", required=True, type=int, help="The cheque that came back.")
@click.option("--due-on", "due_on", required=True, help="The day it is presented again.")
@click.option("--reason", default="", help="Why the desk is trying again.")
@click.option("--on", "redeposited_on", default=None)
@actor_option
@click.pass_obj
def cheque_redeposit(
    runtime: Runtime,
    cheque_id: int,
    due_on: str,
    reason: str,
    redeposited_on: str | None,
    actor: str,
) -> None:
    """Present a cheque that came back a second time, on a new day."""
    from demurly.domain.cheques import redeposit_cheque

    cheque = redeposit_cheque(
        runtime.open(),
        actor=actor,
        cheque_id=cheque_id,
        due_on=due_on,
        reason=reason,
        redeposited_on=redeposited_on or today().isoformat(),
    )
    text = f"cheque\t{cheque['id']}\nstatus\t{cheque['status']}\ndue_on\t{cheque['due_on']}"
    text += f"\nnote\t{cheque['note']}"
    emit(cheque, as_json=runtime.as_json, text=text)


@cheque_group.command("replace")
@click.option("--id", "cheque_id", required=True, type=int, help="The cheque that came back.")
@click.option("--reference", required=True, help="The number on the new cheque.")
@click.option("--due-on", "due_on", required=True)
@click.option("--received-on", "received_on", default=None)
@click.option("--amount", default=None, help="Only when the replacement is for a different sum.")
@click.option("--bank", default="", help="The bank on the new cheque.")
@click.option("--note", default="")
@actor_option
@click.pass_obj
def cheque_replace(
    runtime: Runtime,
    cheque_id: int,
    reference: str,
    due_on: str,
    received_on: str | None,
    amount: str | None,
    bank: str,
    note: str,
    actor: str,
) -> None:
    """Record the cheque a customer gave in place of one that came back."""
    replacement = replace_cheque(
        runtime.open(),
        actor=actor,
        cheque_id=cheque_id,
        received_on=received_on or today().isoformat(),
        due_on=due_on,
        amount=amount,
        reference=reference,
        bank=bank,
        note=note,
    )
    text = f"cheque\t{replacement['id']}\nreference\t{replacement['reference']}"
    text += f"\namount\t{replacement['amount']}\ndue_on\t{replacement['due_on']}"
    emit(replacement, as_json=runtime.as_json, text=text)


@cheque_group.command("list")
@customer_option
@click.option(
    "--status",
    "status",
    default=None,
    type=click.Choice(("held", "cleared", "bounced", "cancelled")),
    help="One state of the drawer only.",
)
@click.option(
    "--due-within",
    "due_within",
    default=None,
    type=int,
    help="Only the held cheques falling due in this many days.",
)
@click.option(
    "--by-month",
    "by_month",
    is_flag=True,
    help="Read the held paper by the month it falls due.",
)
@click.pass_obj
def cheque_list(
    runtime: Runtime,
    customer_code: str | None,
    status: str | None,
    due_within: int | None,
    by_month: bool,
) -> None:
    """The drawer, soonest due first."""
    payload = cheque_register(
        runtime.open(),
        as_of=today().isoformat(),
        customer_code=customer_code,
        status=status,
        due_within=due_within,
    )
    text = table(
        payload["cheques"],
        [
            "id",
            "customer",
            "reference",
            "due_on",
            "amount",
            "status",
            "days_left",
            "replaced_by",
            "note",
        ],
    )
    if by_month:
        text += "\n" + table(payload["by_month"], ["month", "cheques", "amount"])
    else:
        text += "\n" + table(payload["maturity"], ["band", "cheques", "amount"])
    text += f"\ncount\t{payload['count']}"
    text += f"\nheld\t{payload['held']}"
    text += f"\noverdue\t{payload['overdue']}"
    emit(payload, as_json=runtime.as_json, text=text)


__all__ = ["cheque_group", "register"]
