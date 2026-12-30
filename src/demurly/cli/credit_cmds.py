"""Credit stops: putting an account on hold by hand and lifting it again.

The arithmetic holds live in the reports; this module is only the register of
stops a person decided on, so the desk can see why an account is stopped and who
stopped it without reading the audit log.
"""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import actor_option, customer_option
from demurly.cli.render import emit, table
from demurly.domain.credit_holds import credit_holds, place_credit_hold, release_credit_hold
from demurly.domain.segment_policies import (
    remove_segment_policy,
    segment_policies,
    set_segment_policy,
)


def register(group: click.Group) -> None:
    """Attach the credit commands to the root group."""
    group.add_command(credit_group)


@click.group("credit")
def credit_group() -> None:
    """Stopping an account by hand, and lifting the stop."""


@credit_group.command("hold")
@click.option("--customer", "customer_code", required=True)
@click.option("--reason", required=True, help="Why the account is stopped.")
@click.option("--on", "placed_on", default=None, help="The day the stop applies from.")
@actor_option
@click.pass_obj
def credit_hold(
    runtime: Runtime, customer_code: str, reason: str, placed_on: str | None, actor: str
) -> None:
    """Stop a customer's account until someone lifts it."""
    hold = place_credit_hold(
        runtime.open(),
        actor=actor,
        customer_code=customer_code,
        reason=reason,
        placed_on=placed_on,
    )
    emit(
        hold,
        as_json=runtime.as_json,
        text=f"customer\t{hold['customer']}\nplaced_on\t{hold['placed_on']}"
        f"\nexposure\t{hold['exposure']}\nreason\t{hold['reason']}",
    )


@credit_group.command("release")
@click.option("--customer", "customer_code", required=True)
@click.option("--reason", "reason", default="", help="Why the stop no longer applies.")
@click.option("--on", "released_on", default=None, help="The day the stop was lifted.")
@actor_option
@click.pass_obj
def credit_release(
    runtime: Runtime, customer_code: str, reason: str, released_on: str | None, actor: str
) -> None:
    """Lift the standing hold on a customer."""
    hold = release_credit_hold(
        runtime.open(),
        actor=actor,
        customer_code=customer_code,
        reason=reason,
        released_on=released_on,
    )
    emit(
        hold,
        as_json=runtime.as_json,
        text=f"customer\t{hold['customer']}\nreleased_on\t{hold['released_on']}",
    )


@credit_group.command("holds")
@customer_option
@click.option("--all", "all_holds", is_flag=True, help="Include the holds already lifted.")
@click.option(
    "--stale",
    "stale_days",
    default=None,
    type=int,
    help="Only the stops that have stood this many days or more.",
)
@click.pass_obj
def credit_holds_list(
    runtime: Runtime, customer_code: str | None, all_holds: bool, stale_days: int | None
) -> None:
    """The hold register, newest first."""
    payload = credit_holds(
        runtime.open(),
        open_only=not all_holds,
        customer_code=customer_code,
        stale_days=stale_days,
    )
    text = table(
        payload["holds"],
        ["customer", "placed_on", "days_held", "age_band", "exposure", "reason", "open"],
    )
    text += f"\ncount\t{payload['count']}"
    text += f"\nopen\t{payload['summary']['open']}"
    text += f"\noldest_days\t{payload['summary']['oldest_days']}"
    text += "\n" + table(payload["ageing"], ["band", "holds"])
    emit(payload, as_json=runtime.as_json, text=text)


@credit_group.command("policy")
@click.option("--segment", "segment", required=True)
@click.option("--terms", "payment_terms_days", default=None, type=int)
@click.option("--credit-limit", "credit_limit", default=None)
@click.option("--claim-window", "claim_window_days", default=None, type=int)
@actor_option
@click.pass_obj
def credit_policy_set(
    runtime: Runtime,
    segment: str,
    payment_terms_days: int | None,
    credit_limit: str | None,
    claim_window_days: int | None,
    actor: str,
) -> None:
    """Write down the terms a segment trades on."""
    from demurly.domain.money import parse_cents

    policy = set_segment_policy(
        runtime.open(),
        actor=actor,
        segment=segment,
        payment_terms_days=payment_terms_days,
        credit_limit_cents=None
        if credit_limit is None
        else parse_cents(credit_limit, field="credit_limit"),
        claim_window_days=claim_window_days,
    )
    emit(
        policy,
        as_json=runtime.as_json,
        text=f"segment\t{policy['segment']}\nterms\t{policy['payment_terms_days']}"
        f"\ncredit_limit\t{policy['credit_limit']}"
        f"\nclaim_window\t{policy['claim_window_days']}",
    )


@credit_group.command("policies")
@click.pass_obj
def credit_policy_list(runtime: Runtime) -> None:
    """The terms each segment trades on."""
    payload = segment_policies(runtime.open())
    text = table(
        payload["policies"], ["segment", "payment_terms_days", "credit_limit", "claim_window_days"]
    )
    text += f"\ncount\t{payload['count']}"
    text += f"\ndefault_terms_days\t{payload['default_terms_days']}"
    emit(payload, as_json=runtime.as_json, text=text)


@credit_group.command("policy-remove")
@click.option("--segment", "segment", required=True)
@actor_option
@click.pass_obj
def credit_policy_remove(runtime: Runtime, segment: str, actor: str) -> None:
    """Drop a segment's policy, back to the desk default."""
    payload = remove_segment_policy(runtime.open(), actor=actor, segment=segment)
    emit(
        payload,
        as_json=runtime.as_json,
        text=f"segment\t{payload['segment']}\nremoved\t{payload['removed']}",
    )


COMMANDS = (credit_group,)

__all__ = ["COMMANDS", "register"]
