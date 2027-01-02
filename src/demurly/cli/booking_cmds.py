"""Booking commands: open a booking, close it, and adjust its free days.

A booking owns the moves and the invoices, so it is the unit a desk talks about.
These commands sit apart from the equipment registries they refer to.
"""

from __future__ import annotations

from typing import Any

import click

from demurly.cli.main import Runtime
from demurly.cli.render import emit, table
from demurly.domain.bookings import adjust_free_days, close_booking, open_booking
from demurly.specs.enums import BookingStatus
from demurly.store import equipment, moves
from demurly.store.query import fetch_all


def register(group: click.Group) -> None:
    """Attach the booking commands to the root group."""
    group.add_command(booking_group)


@click.group("booking")
def booking_group() -> None:
    """Bookings that own moves and invoices."""


@booking_group.command("open")
@click.option("--code", required=True)
@click.option("--customer", "customer_code", required=True)
@click.option("--carrier", "carrier_code", required=True)
@click.option("--bl", "bl_number", required=True)
@click.option("--vessel", required=True)
@click.option("--voyage", required=True)
@click.option("--opened", "opened_on", required=True)
@click.option("--actor", required=True)
@click.pass_obj
def booking_open(
    runtime: Runtime,
    code: str,
    customer_code: str,
    carrier_code: str,
    bl_number: str,
    vessel: str,
    voyage: str,
    opened_on: str,
    actor: str,
) -> None:
    """Open a booking."""
    record = open_booking(
        runtime.open(),
        actor=actor,
        code=code,
        customer_code=customer_code,
        carrier_code=carrier_code,
        bl_number=bl_number,
        vessel=vessel,
        voyage=voyage,
        opened_on=opened_on,
    )
    emit(
        record,
        as_json=runtime.as_json,
        text=table([record], ["code", "customer_code", "bl_number", "status"]),
    )


@booking_group.command("close")
@click.option("--code", required=True)
@click.option("--closed", "closed_on", required=True)
@click.option("--force", is_flag=True, help="Close even when a container still has an open clock.")
@click.option("--actor", required=True)
@click.pass_obj
def booking_close(runtime: Runtime, code: str, closed_on: str, force: bool, actor: str) -> None:
    """Close a booking."""
    record = close_booking(runtime.open(), actor=actor, code=code, closed_on=closed_on, force=force)
    emit(record, as_json=runtime.as_json, text=table([record], ["code", "closed_on", "status"]))


def _keeps_old_charge(clock: dict[str, Any]) -> str:
    """What the desk still has to do for a clock priced before its free time changed."""
    if clock["invoice"]:
        told = f"Invoice {clock['invoice']} bills clock #{clock['period_id']} on the old free time."
        if not clock.get("voidable", True):
            told += " A corrected move changed it since, so it cannot be voided."
            if not clock["steps"]:
                told += " Its charge stays as it is."
        if clock["steps"]:
            told += " Run in this order:" + "".join(f"\n  {step}" for step in clock["steps"])
        return told
    return (
        f"Clock #{clock['period_id']} was priced before this change and keeps its old charge. "
        f"Run: {clock['steps'][0]}"
    )


@booking_group.command("free-days")
@click.option("--code", required=True)
@click.option("--kind", required=True, type=click.Choice(["demurrage", "detention"]))
@click.option(
    "--days", required=True, type=int, help="Positive extends free time, negative cuts it."
)
@click.option("--reason", required=True)
@click.option("--actor", required=True)
@click.pass_obj
def booking_free_days(
    runtime: Runtime, code: str, kind: str, days: int, reason: str, actor: str
) -> None:
    """Record a negotiated change to a booking's free time."""
    from demurly.specs.enums import ChargeKind

    record = adjust_free_days(
        runtime.open(),
        actor=actor,
        code=code,
        kind=ChargeKind.parse(kind, field="kind"),
        days=days,
        reason=reason,
    )
    emit(
        record,
        as_json=runtime.as_json,
        text=f"{record['booking']}\t{record['charge_kind']}\t{record['days']:+d}\t"
        f"total {record['adjustment_total']:+d}"
        + "".join(f"\n{_keeps_old_charge(clock)}" for clock in record["priced_before"]),
    )


@booking_group.command("list")
@click.option("--status", default=None, type=click.Choice([item.value for item in BookingStatus]))
@click.option("--customer", "customer_code", default=None)
@click.pass_obj
def booking_list(runtime: Runtime, status: str | None, customer_code: str | None) -> None:
    """List bookings."""
    rows = equipment.list_bookings(
        runtime.open().connection,
        status=None if status is None else BookingStatus.parse(status, field="status"),
        customer_code=customer_code,
    )
    emit(
        rows,
        as_json=runtime.as_json,
        text=table(rows, ["code", "customer_code", "carrier_code", "opened_on", "status"]),
    )


@booking_group.command("show")
@click.option("--code", required=True)
@click.option(
    "--accrual",
    "with_accrual",
    is_flag=True,
    help="Also price the clocks still running on this booking.",
)
@click.option("--as-of", "as_of", default=None, help="The day the accrual counts to.")
@click.pass_obj
def booking_show(runtime: Runtime, code: str, with_accrual: bool, as_of: str | None) -> None:
    """Show one booking with its moves and periods."""
    db = runtime.open()
    booking = equipment.get_booking(db.connection, code)
    history = moves.list_moves(db.connection, booking_id=int(booking["id"]))
    periods = fetch_all(
        db.connection,
        """
        SELECT p.id, p.charge_kind, p.start_on, p.end_on, p.billable_days, p.amount_cents, p.status
        FROM charge_periods p WHERE p.booking_id = :id ORDER BY p.start_on
        """,
        {"id": int(booking["id"])},
    )
    free_days = equipment.list_free_days(db.connection, int(booking["id"]))
    text = table(
        periods,
        ["id", "charge_kind", "start_on", "end_on", "billable_days", "amount_cents", "status"],
    )
    if free_days:
        text += "\nfree-day adjustments\n" + table(
            free_days, ["charge_kind", "days", "reason", "created_by"]
        )
    payload: dict[str, object] = {
        "booking": booking,
        "moves": history,
        "periods": periods,
        "free_days": free_days,
    }
    if with_accrual:
        from demurly.domain.accrual import accrual
        from demurly.domain.reporting import today

        running = accrual(
            db,
            as_of=as_of or today().isoformat(),
            booking_code=str(booking["code"]),
        )
        payload["accrual"] = running
        text += f"\naccrued\t{running['accrued']}"
        text += "\n" + table(
            running["clocks"], ["container", "charge_kind", "days_open", "accrued"]
        )
    emit(payload, as_json=runtime.as_json, text=text)
