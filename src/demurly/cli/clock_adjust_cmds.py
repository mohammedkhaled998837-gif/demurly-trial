"""Adjusting a period after it is priced: stops, waivers, repricing and voids.

These change money that already exists, so they sit apart from the commands that
read and price a clock. The clock group attaches them at import time.
"""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import amount_reason_actor_options, charge_kind_option
from demurly.cli.render import emit, table
from demurly.domain.clock_admin import reprice_period
from demurly.domain.money import format_cents
from demurly.domain.period_adjust import void_period, waive_period
from demurly.domain.stops import clock_stops, record_stop
from demurly.specs.enums import ChargeKind


@click.command("stop")
@click.option("--container", "container_number", required=True)
@click.option("--booking", "booking_code", required=True)
@charge_kind_option
@click.option("--from", "start_on", required=True)
@click.option("--to", "end_on", required=True)
@click.option("--reason", required=True)
@click.option("--actor", required=True)
@click.pass_obj
def clock_stop(
    runtime: Runtime,
    container_number: str,
    booking_code: str,
    kind: str,
    start_on: str,
    end_on: str,
    reason: str,
    actor: str,
) -> None:
    """Record days the clock was stopped: a closure, a hold, a strike."""
    result = record_stop(
        runtime.open(),
        actor=actor,
        container_number=container_number,
        booking_code=booking_code,
        kind=ChargeKind.parse(kind, field="kind"),
        start_on=start_on,
        end_on=end_on,
        reason=reason,
    )
    stop = result["stop"]
    emit(
        result,
        as_json=runtime.as_json,
        text=f"stopped\t{stop['start_on']}..{stop['end_on']}\t{stop['reason']}",
    )


@click.command("stops")
@click.option("--container", "container_number", required=True)
@click.option("--booking", "booking_code", required=True)
@charge_kind_option
@click.pass_obj
def clock_stops_command(
    runtime: Runtime, container_number: str, booking_code: str, kind: str
) -> None:
    """List the stops recorded against one clock."""
    rows = clock_stops(
        runtime.open(),
        container_number=container_number,
        booking_code=booking_code,
        kind=ChargeKind.parse(kind, field="kind"),
    )
    emit(
        rows,
        as_json=runtime.as_json,
        text=table(rows, ["id", "start_on", "end_on", "reason", "created_by"]),
    )


@click.command("waive")
@click.option("--id", "period_id", required=True, type=int)
@click.option("--on", "waived_on", required=True)
@amount_reason_actor_options
@click.pass_obj
def clock_waive(
    runtime: Runtime, period_id: int, waived_on: str, amount: str, reason: str, actor: str
) -> None:
    """Give up part of a period as goodwill, before it is invoiced."""
    view = waive_period(
        runtime.open(),
        actor=actor,
        period_id=period_id,
        waived_on=waived_on,
        amount=amount,
        reason=reason,
    )
    period = view["period"]
    emit(
        view,
        as_json=runtime.as_json,
        text=f"period\t{period['id']}\t{period['status']}"
        f"\nwaived\t{format_cents(int(view['waived_cents']))}",
    )


@click.command("reprice")
@click.option("--id", "period_id", required=True, type=int)
@click.option("--actor", required=True)
@click.pass_obj
def clock_reprice(runtime: Runtime, period_id: int, actor: str) -> None:
    """Recompute a period that is neither invoiced nor under an open dispute."""
    view = reprice_period(runtime.open(), actor=actor, period_id=period_id)
    period = view["period"]
    emit(
        view,
        as_json=runtime.as_json,
        text=f"period\t{period['id']}\t{period['status']}"
        f"\nbillable_days\t{period['billable_days']}"
        f"\namount\t{format_cents(int(period['amount_cents']))}",
    )


@click.command("void")
@click.option("--period", "period_id", required=True, type=int)
@click.option("--reason", required=True)
@click.option("--actor", required=True)
@click.pass_obj
def clock_void(runtime: Runtime, period_id: int, reason: str, actor: str) -> None:
    """Void a period that has not been invoiced or disputed."""
    period = void_period(runtime.open(), actor=actor, period_id=period_id, reason=reason)
    emit(
        period,
        as_json=runtime.as_json,
        text=f"period\t{period['id']}\t{period['status']}",
    )


COMMANDS: tuple[click.Command, ...] = (
    clock_stop,
    clock_stops_command,
    clock_waive,
    clock_reprice,
    clock_void,
)
