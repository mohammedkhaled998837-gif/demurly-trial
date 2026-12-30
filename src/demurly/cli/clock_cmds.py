"""Commands for the charge clocks: preview, compute, reprice, void."""

from __future__ import annotations

import click

from demurly.cli.clock_adjust_cmds import COMMANDS as ADJUST_COMMANDS
from demurly.cli.main import Runtime
from demurly.cli.options import charge_kind_option
from demurly.cli.render import emit, table
from demurly.domain.clock import preview_period
from demurly.domain.clock_admin import (
    clocks_in_flight,
    compute_booking,
    period_view,
)
from demurly.domain.dates import parse_date
from demurly.domain.money import format_cents
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind, PeriodStatus
from demurly.store import periods


def register(group: click.Group) -> None:
    """Attach the clock commands to the root group."""
    group.add_command(clock_group)


@click.group("clock")
def clock_group() -> None:
    """Price the time a container spends outside its free period."""


for _command in ADJUST_COMMANDS:
    clock_group.add_command(_command)


@clock_group.command("preview")
@click.option("--container", "container_number", required=True)
@click.option("--booking", "booking_code", required=True)
@charge_kind_option
@click.pass_obj
def clock_preview(runtime: Runtime, container_number: str, booking_code: str, kind: str) -> None:
    """Price a clock without storing a period."""
    pricing = preview_period(
        runtime.open(),
        container_number=container_number,
        booking_code=booking_code,
        kind=ChargeKind.parse(kind, field="kind"),
    )
    payload = pricing.as_dict()
    payload["amount"] = format_cents(pricing.amount_cents)
    emit(
        payload,
        as_json=runtime.as_json,
        text="\n".join(f"{key}\t{value}" for key, value in payload.items()),
    )


@clock_group.command("compute")
@click.option("--container", "container_number", required=True)
@click.option("--booking", "booking_code", required=True)
@charge_kind_option
@click.option("--actor", required=True)
@click.pass_obj
def clock_compute(
    runtime: Runtime, container_number: str, booking_code: str, kind: str, actor: str
) -> None:
    """Price a clock and store the charge period."""
    period = compute_period(
        runtime.open(),
        actor=actor,
        container_number=container_number,
        booking_code=booking_code,
        kind=ChargeKind.parse(kind, field="kind"),
    )
    emit(
        period,
        as_json=runtime.as_json,
        text=f"period\t{period['id']}\t{period['charge_kind']}\t{period['start_on']}..{period['end_on']}\t"
        f"{period['billable_days']}d\t{format_cents(int(period['amount_cents']))}\t{period['status']}",
    )


@clock_group.command("compute-booking")
@click.option("--booking", "booking_code", required=True)
@click.option("--actor", required=True)
@click.pass_obj
def clock_compute_booking(runtime: Runtime, booking_code: str, actor: str) -> None:
    """Price every demurrage and detention clock on a booking."""
    result = compute_booking(runtime.open(), actor=actor, booking_code=booking_code)
    text = table(
        result["computed"],
        ["container", "kind", "period_id", "billable_days", "amount_cents", "status"],
    )
    if result["skipped"]:
        text += "\nskipped\n" + table(result["skipped"], ["container", "kind", "code", "detail"])
    emit(result, as_json=runtime.as_json, text=text)
    if not result["ok"]:
        raise SystemExit(1)


@clock_group.command("list")
@click.option("--status", default=None, type=click.Choice([item.value for item in PeriodStatus]))
@click.option("--customer", "customer_code", default=None)
@click.option("--booking", "booking_code", default=None)
@click.option("--from", "start_from", default=None, help="Earliest start date, inclusive.")
@click.option("--to", "start_to", default=None, help="Latest start date, inclusive.")
@click.pass_obj
def clock_list(
    runtime: Runtime,
    status: str | None,
    customer_code: str | None,
    booking_code: str | None,
    start_from: str | None,
    start_to: str | None,
) -> None:
    """List computed charge periods."""
    rows = periods.list_periods(
        runtime.open().connection,
        status=None if status is None else PeriodStatus.parse(status, field="status"),
        customer_code=customer_code,
        booking_code=booking_code,
        start_from=None if start_from is None else parse_date(start_from, field="from").isoformat(),
        start_to=None if start_to is None else parse_date(start_to, field="to").isoformat(),
    )
    for row in rows:
        row["amount"] = format_cents(int(row["amount_cents"]))
    emit(
        rows,
        as_json=runtime.as_json,
        text=table(
            rows,
            [
                "id",
                "container_number",
                "charge_kind",
                "start_on",
                "end_on",
                "billable_days",
                "amount",
                "status",
            ],
        ),
    )


@clock_group.command("show")
@click.option("--period", "period_id", required=True, type=int)
@click.pass_obj
def clock_show(runtime: Runtime, period_id: int) -> None:
    """Show one charge period with the tariff terms that priced it."""
    view = period_view(runtime.open(), period_id)
    period = view["period"]
    text = (
        f"period\t{period['id']}\t{period['charge_kind']}\t{period['start_on']}..{period['end_on']}"
        f"\nelapsed\t{period['elapsed_days']}\nfree\t{period['free_days']}"
        f"\nbillable\t{period['billable_days']}\namount\t{format_cents(int(period['amount_cents']))}"
        f"\nstatus\t{period['status']}\nfree days in tariff\t{view['tariff']['free_days']}"
        f"\nbasis\t{view['tariff']['day_basis']}"
    )
    emit(view, as_json=runtime.as_json, text=text)


@clock_group.command("open")
@click.pass_obj
def clock_open(runtime: Runtime) -> None:
    """List containers whose clock is still running."""
    rows = clocks_in_flight(runtime.open())
    emit(
        rows,
        as_json=runtime.as_json,
        text=table(rows, ["container_number", "booking_code", "last_move", "occurred_on"]),
    )
