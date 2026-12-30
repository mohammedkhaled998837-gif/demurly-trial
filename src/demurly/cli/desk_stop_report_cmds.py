"""The stop and hold reports: what took the clock off, and who was stopped.

Attached to the report group at import time, beside the control reports."""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import as_of_option
from demurly.cli.render import emit, table
from demurly.domain import reporting


@click.command("stop-coverage")
@click.pass_obj
def report_stop_coverage(runtime: Runtime) -> None:
    """How much of the fleet has ever had its clock stopped."""
    from demurly.domain.stop_coverage import stop_coverage

    payload = stop_coverage(runtime.open())
    text = table(payload["containers"], ["container", "status", "stops", "days"])
    text += f"\ncontainers\t{payload['count']}\tstopped {payload['stopped']}"
    text += f"\tcoverage {payload['coverage']}%\tdays {payload['days']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("stop-reasons")
@click.pass_obj
def report_stop_reasons(runtime: Runtime) -> None:
    """The reasons the clock was stopped, and the days each one took."""
    from demurly.domain.stop_reasons import stop_reasons

    payload = stop_reasons(runtime.open())
    text = table(
        payload["reasons"],
        ["reason", "stops", "days", "average_days", "containers", "share_of_days"],
    )
    text += f"\nreasons\t{payload['count']}\tstops {payload['stops']}\tdays {payload['days']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("stop-backdating")
@click.pass_obj
def report_stop_backdating(runtime: Runtime) -> None:
    """Stops that start before the box they sit on landed."""
    from demurly.domain.stop_backdating import stop_backdating

    payload = stop_backdating(runtime.open())
    text = table(
        payload["stops"],
        [
            "stop",
            "container",
            "booking",
            "customer",
            "discharged_on",
            "start_on",
            "days_before",
            "reason",
        ],
    )
    text += "\n" + table(payload["by_recorder"], ["recorded_by", "stops", "days"])
    text += f"\nstops\t{payload['count']}\tdays before {payload['days']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("stop-share-of-clock")
@click.pass_obj
def report_stop_share_of_clock(runtime: Runtime) -> None:
    """How much of each clock the stops took off the bill."""
    from demurly.domain.stop_share_of_clock import stop_share_of_clock

    payload = stop_share_of_clock(runtime.open())
    text = table(
        payload["kinds"],
        ["kind", "elapsed_days", "stopped_days", "stops", "stopped_share", "billed_days"],
    )
    text += f"\nelapsed\t{payload['elapsed_days']}\tstopped {payload['stopped_days']}"
    text += f"\tshare {payload['stopped_share']}%"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("stop-days-by-month")
@click.option("--months", "months", default=6, show_default=True, help="How many months back.")
@click.pass_obj
def report_stop_days_by_month(runtime: Runtime, months: int) -> None:
    """The stopped days month by month."""
    from demurly.domain.stop_days_by_month import stop_days_by_month

    payload = stop_days_by_month(runtime.open(), months=max(months, 1))
    text = table(payload["months"], ["month", "stops", "containers", "days", "average_days"])
    text += f"\nmonths\t{payload['count']}\tstops {payload['stops']}\tdays {payload['days']}"
    text += f"\tbusiest {payload['busiest_month']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("stop-reason-by-carrier")
@click.pass_obj
def report_stop_reason_by_carrier(runtime: Runtime) -> None:
    """Which carrier's boxes get stopped, and for what."""
    from demurly.domain.stop_reason_by_carrier import stop_reason_by_carrier

    payload = stop_reason_by_carrier(runtime.open())
    text = table(
        payload["pairs"],
        ["carrier", "reason", "stops", "days", "average_days", "share_of_days"],
    )
    text += f"\npairs\t{payload['count']}\tstops {payload['stops']}\tdays {payload['days']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("clock-stops-by-carrier")
@click.pass_obj
def report_clock_stops_by_carrier(runtime: Runtime) -> None:
    """Which carriers' clocks the desk keeps stopping."""
    from demurly.domain.clock_stops_by_carrier import clock_stops_by_carrier

    payload = clock_stops_by_carrier(runtime.open())
    text = table(
        payload["carriers"],
        ["carrier", "stops", "containers", "days", "average_days", "share_of_days"],
    )
    text += f"\ncarriers\t{payload['count']}\tstops {payload['stops']}\tdays {payload['days']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("stop-by-actor")
@click.pass_obj
def report_stop_by_actor(runtime: Runtime) -> None:
    """Who writes the stops, and how much time each of them takes off."""
    from demurly.domain.stop_by_actor import stop_by_actor

    payload = stop_by_actor(runtime.open())
    text = table(
        payload["actors"],
        ["actor", "stops", "containers", "days", "average_days", "share_of_days"],
    )
    text += f"\nactors\t{payload['count']}\tstops {payload['stops']}\tdays {payload['days']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("hold-by-placer")
@click.pass_obj
def report_hold_by_placer(runtime: Runtime) -> None:
    """Who stops the accounts, and who lets them go."""
    from demurly.domain.hold_by_placer import hold_by_placer

    payload = hold_by_placer(runtime.open())
    text = table(
        payload["actors"],
        ["actor", "holds", "standing", "released", "customers", "self_released"],
    )
    text += f"\nactors\t{payload['count']}\tholds {payload['holds']}"
    text += f"\tstanding {payload['standing']}\tself released {payload['self_released']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("stop-day-cost")
@click.pass_obj
def report_stop_day_cost(runtime: Runtime) -> None:
    """What the stopped days were worth at the kind's own rate."""
    from demurly.domain.stop_day_cost import stop_day_cost

    payload = stop_day_cost(runtime.open())
    text = table(
        payload["kinds"],
        ["kind", "stopped_days", "day_rate", "lost", "billed", "lost_share"],
    )
    text += f"\nkinds\t{payload['count']}\tstopped days {payload['stopped_days']}"
    text += f"\tlost {payload['lost']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("hold-days-mix")
@click.pass_obj
def report_hold_days_mix(runtime: Runtime) -> None:
    """How long the stops actually last."""
    from demurly.domain.hold_days_mix import hold_days_mix

    payload = hold_days_mix(runtime.open())
    text = table(payload["bands"], ["band", "holds", "share"])
    text += f"\nholds\t{payload['holds']}\taverage {payload['average_days']} days"
    text += f"\tlongest {payload['longest_days']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("hold-ageing")
@as_of_option
@click.pass_obj
def report_hold_ageing(runtime: Runtime, as_of: str | None) -> None:
    """The credit stops still standing, by how long they have stood."""
    from demurly.domain.hold_ageing import hold_ageing

    payload = hold_ageing(runtime.open(), as_of=as_of or reporting.today().isoformat())
    text = table(payload["holds"], ["hold", "customer", "placed_on", "reason", "days_standing"])
    text += "\n" + table(payload["bands"], ["band", "holds", "amount"])
    text += "\n" + table(payload["by_recorder"], ["placed_by", "holds", "days"])
    text += f"\nstanding\t{payload['count']}\toldest {payload['oldest_days']} days"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("hold-reasons")
@click.pass_obj
def report_hold_reasons(runtime: Runtime) -> None:
    """Why accounts were stopped, and how long each reason kept them stopped."""
    from demurly.domain.hold_reasons import hold_reasons

    payload = hold_reasons(runtime.open())
    text = table(
        payload["reasons"],
        ["reason", "holds", "standing", "released", "customers", "average_days"],
    )
    text += f"\nholds\t{payload['holds']}\tstanding {payload['standing']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("hold-customer-mix")
@click.pass_obj
def report_hold_customer_mix(runtime: Runtime) -> None:
    """Which accounts keep getting stopped."""
    from demurly.domain.hold_customer_mix import hold_customer_mix

    payload = hold_customer_mix(runtime.open())
    text = table(
        payload["accounts"],
        ["customer", "holds", "standing", "released", "average_days", "last_placed"],
    )
    text += f"\naccounts\t{payload['count']}\tholds {payload['holds']}"
    text += f"\tstanding {payload['standing']}\trepeat {payload['repeat_accounts']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("move-count-mix")
@click.pass_obj
def report_move_count_mix(runtime: Runtime) -> None:
    """How many moves a box takes."""
    from demurly.domain.move_count_mix import move_count_mix

    payload = move_count_mix(runtime.open())
    text = table(payload["bands"], ["band", "containers", "share"])
    text += f"\ncontainers\t{payload['containers']}\tmoves {payload['moves']}"
    text += f"\taverage {payload['average_moves']}\tquiet {payload['quiet_containers']}"
    emit(payload, as_json=runtime.as_json, text=text)


COMMANDS: tuple[click.Command, ...] = (
    report_stop_by_actor,
    report_hold_by_placer,
    report_stop_day_cost,
    report_hold_days_mix,
    report_stop_coverage,
    report_stop_reasons,
    report_stop_backdating,
    report_stop_share_of_clock,
    report_stop_days_by_month,
    report_stop_reason_by_carrier,
    report_clock_stops_by_carrier,
    report_hold_ageing,
    report_hold_reasons,
    report_hold_customer_mix,
    report_move_count_mix,
)
