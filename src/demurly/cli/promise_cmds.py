"""Promises to pay: taking one on a call, and closing it when the money lands."""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import actor_option, customer_option
from demurly.cli.render import emit, table
from demurly.domain.promise_chases import chase_list, chase_promise, promise_chases
from demurly.domain.promises import break_promise, keep_promise, promise_payment
from demurly.specs.enums import ChaseChannel
from demurly.store import promises as promises_store


def register(group: click.Group) -> None:
    """Attach the promise commands to the root group."""
    group.add_command(promise_group)


@click.group("promise")
def promise_group() -> None:
    """What a customer said about when they will pay."""


@promise_group.command("add")
@click.option("--invoice", "invoice_number", required=True)
@click.option("--on", "promised_on", required=True, help="The day the money was promised for.")
@click.option("--amount", required=True)
@click.option("--note", default="")
@actor_option
@click.pass_obj
def promise_add(
    runtime: Runtime,
    invoice_number: str,
    promised_on: str,
    amount: str,
    note: str,
    actor: str,
) -> None:
    """Record a promise against an invoice."""
    promise = promise_payment(
        runtime.open(),
        actor=actor,
        invoice_number=invoice_number,
        promised_on=promised_on,
        amount=amount,
        note=note,
    )
    emit(
        promise,
        as_json=runtime.as_json,
        text=table([promise], ["id", "invoice_number", "promised_on", "amount_cents"]),
    )


@promise_group.command("list")
@customer_option
@click.option("--all", "include_settled", is_flag=True, help="Include kept and broken ones.")
@click.pass_obj
def promise_list(runtime: Runtime, customer_code: str | None, include_settled: bool) -> None:
    """List promises, soonest first."""
    rows = promises_store.list_promises(
        runtime.open().connection,
        open_only=not include_settled,
        customer_code=customer_code,
    )
    emit(
        rows,
        as_json=runtime.as_json,
        text=table(
            rows,
            ["id", "invoice_number", "customer_code", "promised_on", "amount_cents", "kept_on"],
        ),
    )


@promise_group.command("extend")
@click.option("--id", "promise_id", required=True, type=int, help="The promise to move.")
@click.option("--to", "to", required=True, help="The new day the money is promised for.")
@click.option("--reason", required=True, help="What the customer asked for.")
@actor_option
@click.pass_obj
def promise_extend(runtime: Runtime, promise_id: int, to: str, reason: str, actor: str) -> None:
    """Move a promise to a later day, keeping the fact that it moved."""
    from demurly.domain.promises import extend_promise

    promise = extend_promise(
        runtime.open(), actor=actor, promise_id=promise_id, to=to, reason=reason
    )
    text = f"promise\t{promise['id']}\npromised_on\t{promise['promised_on']}"
    text += f"\nnote\t{promise['note']}"
    emit(promise, as_json=runtime.as_json, text=text)


@promise_group.command("keep")
@click.option("--id", "promise_id", required=True, type=int)
@click.option("--on", "kept_on", required=True)
@actor_option
@click.pass_obj
def promise_keep(runtime: Runtime, promise_id: int, kept_on: str, actor: str) -> None:
    """Mark a promise as kept."""
    promise = keep_promise(runtime.open(), actor=actor, promise_id=promise_id, kept_on=kept_on)
    emit(promise, as_json=runtime.as_json, text=table([promise], ["id", "kept_on"]))


@promise_group.command("break")
@click.option("--id", "promise_id", required=True, type=int)
@click.option("--on", "broken_on", required=True)
@click.option("--reason", required=True)
@actor_option
@click.pass_obj
def promise_break(
    runtime: Runtime, promise_id: int, broken_on: str, reason: str, actor: str
) -> None:
    """Mark a promise as broken, with the reason."""
    promise = break_promise(
        runtime.open(), actor=actor, promise_id=promise_id, broken_on=broken_on, reason=reason
    )
    emit(promise, as_json=runtime.as_json, text=table([promise], ["id", "broken_on"]))


COMMANDS = (promise_group,)

__all__ = ["COMMANDS", "promise_group", "register"]


@promise_group.command("chase")
@click.option("--id", "promise_id", required=True, type=int)
@click.option("--on", "chased_on", required=True, help="The day the customer was chased.")
@click.option(
    "--channel",
    "channel",
    required=True,
    type=click.Choice([item.value for item in ChaseChannel]),
)
@click.option("--note", default="", help="What the customer said.")
@click.option("--next", "next_on", default=None, help="The day to chase again.")
@actor_option
@click.pass_obj
def promise_chase(
    runtime: Runtime,
    promise_id: int,
    chased_on: str,
    channel: str,
    note: str,
    next_on: str | None,
    actor: str,
) -> None:
    """Record a chase against a standing promise."""
    chase = chase_promise(
        runtime.open(),
        actor=actor,
        promise_id=promise_id,
        chased_on=chased_on,
        channel=ChaseChannel(channel),
        note=note,
        next_on=next_on,
    )
    emit(
        chase,
        as_json=runtime.as_json,
        text=f"promise\t{chase['promise_id']}\nchased_on\t{chase['chased_on']}"
        f"\nchannel\t{chase['channel']}\nnext_on\t{chase['next_on'] or 'none'}",
    )


@promise_group.command("chases")
@click.option("--id", "promise_id", default=None, type=int)
@customer_option
@click.option("--since", "since", default=None)
@click.option("--as-of", "as_of", default=None)
@click.pass_obj
def promise_chase_list(
    runtime: Runtime,
    promise_id: int | None,
    customer_code: str | None,
    since: str | None,
    as_of: str | None,
) -> None:
    """The chase log, newest first, with what is due again."""
    from demurly.domain.reporting import today

    payload = promise_chases(
        runtime.open(),
        as_of=as_of or today().isoformat(),
        promise_id=promise_id,
        customer_code=customer_code,
        since=since,
    )
    text = table(
        payload["chases"], ["promise_id", "customer", "chased_on", "channel", "next_on", "note"]
    )
    text += f"\ncount\t{payload['count']}"
    text += f"\ndue_again\t{payload['due_again_count']}"
    emit(payload, as_json=runtime.as_json, text=text)


@promise_group.command("follow-ups")
@customer_option
@click.option("--as-of", "as_of", default=None)
@click.option(
    "--include-future",
    "include_future",
    is_flag=True,
    help="Also list the follow-ups agreed for later.",
)
@click.pass_obj
def promise_follow_ups(
    runtime: Runtime, customer_code: str | None, as_of: str | None, include_future: bool
) -> None:
    """The chase follow-ups that have come due, soonest first."""
    from demurly.domain.reporting import today

    payload = chase_list(
        runtime.open(),
        as_of=as_of or today().isoformat(),
        customer_code=customer_code,
        include_future=include_future,
    )
    text = table(
        payload["follow_ups"],
        ["promise_id", "customer", "next_on", "days_until", "overdue", "channel"],
    )
    text += f"\ncount\t{payload['count']}"
    text += f"\noverdue\t{payload['overdue_count']}"
    emit(payload, as_json=runtime.as_json, text=text)
