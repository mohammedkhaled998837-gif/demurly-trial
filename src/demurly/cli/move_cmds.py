"""Commands for equipment moves."""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.render import emit, table
from demurly.domain.moves import record_move
from demurly.specs.enums import MoveKind
from demurly.store import equipment, moves


def register(group: click.Group) -> None:
    """Attach the move commands to the root group."""
    group.add_command(move_group)


@click.group("move")
def move_group() -> None:
    """Record and inspect equipment moves."""


@move_group.command("record")
@click.option("--container", "container_number", required=True)
@click.option("--booking", "booking_code", required=True)
@click.option("--kind", required=True, type=click.Choice([item.value for item in MoveKind]))
@click.option("--location", "location_code", required=True)
@click.option("--on", "occurred_on", required=True)
@click.option("--note", default="")
@click.option("--actor", required=True)
@click.pass_obj
def move_record(
    runtime: Runtime,
    container_number: str,
    booking_code: str,
    kind: str,
    location_code: str,
    occurred_on: str,
    note: str,
    actor: str,
) -> None:
    """Record one move."""
    outcome = record_move(
        runtime.open(),
        actor=actor,
        container_number=container_number,
        booking_code=booking_code,
        kind=MoveKind.parse(kind, field="kind"),
        location_code=location_code,
        occurred_on=occurred_on,
        note=note,
    )
    emit(
        {
            "move": outcome.move,
            "container_status": outcome.container_status,
            "closed_clock": outcome.closed_clock,
        },
        as_json=runtime.as_json,
        text=f"{outcome.move['container_number']}\t{outcome.move['kind']}\t"
        f"{outcome.move['occurred_on']}\t{outcome.container_status}",
    )


@move_group.command("list")
@click.option("--container", "container_number", default=None)
@click.option("--booking", "booking_code", default=None)
@click.option("--limit", default=200, type=int)
@click.pass_obj
def move_list(
    runtime: Runtime, container_number: str | None, booking_code: str | None, limit: int
) -> None:
    """List moves for a container or a booking."""
    db = runtime.open()
    container_id = None
    booking_id = None
    if container_number is not None:
        container_id = int(equipment.get_container(db.connection, container_number)["id"])
    if booking_code is not None:
        booking_id = int(equipment.get_booking(db.connection, booking_code)["id"])
    rows = moves.list_moves(
        db.connection, container_id=container_id, booking_id=booking_id, limit=limit
    )
    emit(
        rows,
        as_json=runtime.as_json,
        text=table(rows, ["occurred_on", "container_number", "kind", "location_code", "note"]),
    )
