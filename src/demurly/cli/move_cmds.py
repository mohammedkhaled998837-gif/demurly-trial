"""Commands for equipment moves."""

from __future__ import annotations

from typing import Any

import click

from demurly.cli.main import Runtime
from demurly.cli.render import emit, table
from demurly.domain.moves import record_move, remove_move
from demurly.specs.enums import MoveKind
from demurly.store import equipment, moves


def register(group: click.Group) -> None:
    """Attach the move commands to the root group."""
    group.add_command(move_group)


@click.group("move")
def move_group() -> None:
    """Record and inspect equipment moves."""


def _changes_text(changes: list[dict[str, Any]]) -> str:
    """The dated corrections of one move, as a person reads them."""
    return "; ".join(
        f"{change['previous_on']} to {change['occurred_on']} by {change['actor']}: "
        f"{change['reason']}"
        for change in changes
    )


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
    for row in rows:
        changes = moves.list_changes(db.connection, int(row["id"]))
        row["original_on"] = changes[0]["previous_on"] if changes else row["occurred_on"]
        row["changes"] = changes
    emit(
        rows,
        as_json=runtime.as_json,
        text=table(
            [{**row, "changes": _changes_text(row["changes"])} for row in rows],
            [
                "id",
                "occurred_on",
                "container_number",
                "kind",
                "location_code",
                "note",
                "original_on",
                "recorded_by",
                "created_at",
                "changes",
            ],
        ),
    )


@move_group.command("remove")
@click.option("--id", "move_id", type=int, required=True)
@click.option("--reason", required=True)
@click.option("--actor", required=True)
@click.pass_obj
def move_remove(runtime: Runtime, move_id: int, reason: str, actor: str) -> None:
    """Take back a container's newest move, recorded on the wrong box or booking."""
    result = remove_move(runtime.open(), actor=actor, move_id=move_id, reason=reason)
    emit(
        result,
        as_json=runtime.as_json,
        text=f"{result['kind']} #{move_id} of {result['container']} on {result['occurred_on']} "
        f"removed. The container is {result['container_status']}.",
    )


@move_group.command("correct")
@click.option("--id", "move_id", type=int)
@click.option("--container", "container_number")
@click.option("--booking", "booking_code")
@click.option("--kind", type=click.Choice([item.value for item in MoveKind]))
@click.option("--on", "occurred_on", required=True)
@click.option("--actor", required=True)
@click.option("--reason", required=True)
@click.pass_obj
def move_correct(
    runtime: Runtime,
    move_id: int | None,
    container_number: str | None,
    booking_code: str | None,
    kind: str | None,
    occurred_on: str,
    actor: str,
    reason: str,
) -> None:
    """Correct a move by ID or by container, booking and kind."""
    from demurly.domain.corrections import correct_move

    result = correct_move(
        runtime.open(),
        move_id=move_id,
        container_number=container_number,
        booking_code=booking_code,
        kind=kind,
        occurred_on=occurred_on,
        actor=actor,
        reason=reason,
    )
    lines = [
        f"{result['kind']} #{result['id']} {result['previous_on']} to {occurred_on} "
        f"by {actor} at {result['changed_at']} ({reason})"
    ]
    for row in result["clocks"]:
        lines.append("  ".join(f"{key} {value}" for key, value in row.items()))
    emit(result, as_json=runtime.as_json, text="\n".join(lines))
