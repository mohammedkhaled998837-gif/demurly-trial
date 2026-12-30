"""Option stacks that several commands share.

Two commands that undo something ask for the same three things: the day it was
undone, why, and who did it. Spelling those decorators out per command is how
they drift apart, so the stacks live here and each command applies one.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

import click

from demurly.specs.enums import ChargeKind, DayBasis

Command = TypeVar("Command", bound=Callable[..., Any])


def reversal_options(command: Command) -> Command:
    """The day, the reason and the actor every reversal records."""
    for option in reversed(
        (
            click.option("--reversed-on", "reversed_on", required=True),
            click.option("--reason", required=True),
            click.option("--actor", required=True),
        )
    ):
        command = option(command)
    return command


def amount_reason_actor_options(command: Command) -> Command:
    """The amount, the reason and the actor an adjustment records."""
    for option in reversed(
        (
            click.option("--amount", required=True),
            click.option("--reason", required=True),
            click.option("--actor", required=True),
        )
    ):
        command = option(command)
    return command


def charge_kind_option(command: Command) -> Command:
    """The charge kind a clock or a rate card is about, offered the same way."""
    return click.option(
        "--kind", required=True, type=click.Choice([item.value for item in ChargeKind])
    )(command)


def tariff_terms_options(command: Command) -> Command:
    """The terms of a tariff: which charge, how many free days, on what basis, at what tiers."""
    for option in reversed(
        (
            click.option("--type", "type_code", required=True),
            charge_kind_option,
            click.option("--free-days", required=True, type=int),
            click.option(
                "--basis", required=True, type=click.Choice([item.value for item in DayBasis])
            ),
            click.option("--tiers", "tiers_inline", default=None),
            click.option(
                "--tiers-file",
                type=click.Path(path_type=Path, exists=True),
                default=None,
            ),
        )
    ):
        command = option(command)
    return command


def actor_option(command: Command) -> Command:
    """The person or desk a writing command acts as."""
    return click.option("--actor", required=True)(command)


def customer_option(command: Command) -> Command:
    """One account only: the narrowing every money report grew."""
    return click.option("--customer", "customer_code", default=None, help="One customer only.")(
        command
    )


def as_of_option(command: Command) -> Command:
    """The day a report counts to, when the caller wants a date other than today."""
    return click.option("--as-of", "as_of", default=None)(command)
