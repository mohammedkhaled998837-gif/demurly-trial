"""Commands for equipment types, containers and bookings."""

from __future__ import annotations

import click

from demurly.cli import booking_cmds
from demurly.cli.main import Runtime
from demurly.cli.render import emit, table
from demurly.domain.bookings import retire_container
from demurly.domain.moves import move_history
from demurly.domain.registry import register_container, register_container_type
from demurly.specs.enums import ContainerStatus
from demurly.store import equipment


def register(group: click.Group) -> None:
    """Attach the equipment and booking commands to the root group."""
    group.add_command(type_group)
    group.add_command(container_group)
    booking_cmds.register(group)


@click.group("type")
def type_group() -> None:
    """Container equipment types."""


@type_group.command("add")
@click.option("--code", required=True)
@click.option("--name", required=True)
@click.option("--teu", "nominal_teu", required=True, type=int)
@click.option("--actor", required=True)
@click.pass_obj
def type_add(runtime: Runtime, code: str, name: str, nominal_teu: int, actor: str) -> None:
    """Register a container type."""
    record = register_container_type(
        runtime.open(), actor=actor, code=code, name=name, nominal_teu=nominal_teu
    )
    emit(record, as_json=runtime.as_json, text=table([record], ["code", "name", "nominal_teu"]))


@type_group.command("list")
@click.pass_obj
def type_list(runtime: Runtime) -> None:
    """List container types."""
    rows = equipment.list_container_types(runtime.open().connection)
    emit(rows, as_json=runtime.as_json, text=table(rows, ["code", "name", "nominal_teu"]))


@click.group("container")
def container_group() -> None:
    """Container equipment."""


@container_group.command("add")
@click.option("--number", required=True)
@click.option("--type", "type_code", required=True)
@click.option("--carrier", "carrier_code", required=True)
@click.option("--owner", "owner_code", default=None)
@click.option("--actor", required=True)
@click.pass_obj
def container_add(
    runtime: Runtime,
    number: str,
    type_code: str,
    carrier_code: str,
    owner_code: str | None,
    actor: str,
) -> None:
    """Register a container after validating its ISO 6346 check digit."""
    record = register_container(
        runtime.open(),
        actor=actor,
        number=number,
        type_code=type_code,
        carrier_code=carrier_code,
        owner_code=owner_code,
    )
    emit(
        record,
        as_json=runtime.as_json,
        text=table([record], ["number", "type_code", "carrier_code", "status"]),
    )


@container_group.command("list")
@click.option("--status", default=None, type=click.Choice([item.value for item in ContainerStatus]))
@click.option("--carrier", "carrier_code", default=None)
@click.pass_obj
def container_list(runtime: Runtime, status: str | None, carrier_code: str | None) -> None:
    """List containers."""
    rows = equipment.list_containers(
        runtime.open().connection,
        status=None if status is None else ContainerStatus.parse(status, field="status"),
        carrier_code=carrier_code,
    )
    emit(
        rows,
        as_json=runtime.as_json,
        text=table(rows, ["number", "type_code", "carrier_code", "status"]),
    )


@container_group.command("retire")
@click.option("--number", required=True)
@click.option("--reason", required=True)
@click.option("--actor", required=True)
@click.pass_obj
def container_retire(runtime: Runtime, number: str, reason: str, actor: str) -> None:
    """Retire equipment that has no clock running."""
    record = retire_container(runtime.open(), actor=actor, number=number, reason=reason)
    emit(record, as_json=runtime.as_json, text=f"{record['number']}\t{record['status']}")


@container_group.command("show")
@click.option("--number", required=True)
@click.pass_obj
def container_show(runtime: Runtime, number: str) -> None:
    """Show one container with its move history."""
    result = move_history(runtime.open(), number)
    emit(
        result,
        as_json=runtime.as_json,
        text=table(result["moves"], ["occurred_on", "kind", "location_code", "note"]),
    )
