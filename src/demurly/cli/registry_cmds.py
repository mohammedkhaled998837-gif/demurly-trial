"""Commands for places, carriers and customers."""

from __future__ import annotations

from pathlib import Path

import click

from demurly.cli.main import Runtime
from demurly.cli.render import emit, table
from demurly.domain.calendar import register_holiday
from demurly.domain.csv_io import import_holidays
from demurly.domain.registry import (
    register_carrier,
    register_location,
)
from demurly.specs.enums import LocationKind
from demurly.store import audit, organisation


def register(group: click.Group) -> None:
    """Attach the registry commands to the root group."""
    group.add_command(location_group)
    group.add_command(carrier_group)


@click.group("location")
def location_group() -> None:
    """Ports, depots and warehouses."""


@location_group.command("add")
@click.option("--code", required=True)
@click.option("--name", required=True)
@click.option("--kind", required=True, type=click.Choice([item.value for item in LocationKind]))
@click.option("--country", "country_code", default=None)
@click.option("--actor", required=True)
@click.pass_obj
def location_add(
    runtime: Runtime, code: str, name: str, kind: str, country_code: str | None, actor: str
) -> None:
    """Register a location."""
    record = register_location(
        runtime.open(),
        actor=actor,
        code=code,
        name=name,
        kind=LocationKind.parse(kind, field="kind"),
        country_code=country_code,
    )
    emit(
        record,
        as_json=runtime.as_json,
        text=table([record], ["code", "name", "kind", "country_code"]),
    )


@location_group.command("list")
@click.option("--kind", default=None, type=click.Choice([item.value for item in LocationKind]))
@click.pass_obj
def location_list(runtime: Runtime, kind: str | None) -> None:
    """List locations."""
    rows = organisation.list_locations(
        runtime.open().connection,
        kind=None if kind is None else LocationKind.parse(kind, field="kind"),
    )
    emit(rows, as_json=runtime.as_json, text=table(rows, ["code", "name", "kind", "country_code"]))


@location_group.group("holiday")
def holiday_group() -> None:
    """Holiday calendars for working-day clocks."""


@holiday_group.command("add")
@click.option("--location", "location_code", required=True)
@click.option("--day", required=True)
@click.option("--name", required=True)
@click.option("--actor", required=True)
@click.pass_obj
def holiday_add(runtime: Runtime, location_code: str, day: str, name: str, actor: str) -> None:
    """Add a holiday to a location."""
    db = runtime.open()
    location = organisation.get_location(db.connection, location_code)
    with db.transaction() as conn:
        register_holiday(conn, location_id=int(location["id"]), day=day, name=name)
        audit.record(
            conn,
            actor=actor,
            action="holiday.registered",
            entity="location",
            entity_id=int(location["id"]),
            detail={"day": day, "name": name},
        )
    emit(
        {"location": location["code"], "day": day, "name": name},
        as_json=runtime.as_json,
        text=f"{location['code']}\t{day}\t{name}",
    )


@holiday_group.command("import")
@click.option("--location", "location_code", required=True)
@click.option("--file", "path", required=True, type=click.Path(path_type=Path, exists=True))
@click.option("--actor", required=True)
@click.pass_obj
def holiday_import(runtime: Runtime, location_code: str, path: Path, actor: str) -> None:
    """Import a location's holidays from a CSV of day and name."""
    report = import_holidays(runtime.open(), actor=actor, location_code=location_code, path=path)
    payload = report.as_dict()
    lines = [f"accepted\t{report.accepted}", f"rejected\t{len(report.rejected)}"]
    for item in report.rejected:
        lines.append(f"line {item['line']}\t{item['code']}\t{item['detail']}")
    emit(payload, as_json=runtime.as_json, text="\n".join(lines))
    if not report.ok:
        raise SystemExit(1)


@holiday_group.command("list")
@click.option("--location", "location_code", required=True)
@click.pass_obj
def holiday_list(runtime: Runtime, location_code: str) -> None:
    """List a location's holidays."""
    db = runtime.open()
    location = organisation.get_location(db.connection, location_code)
    rows = organisation.list_holidays(db.connection, int(location["id"]))
    emit(rows, as_json=runtime.as_json, text=table(rows, ["day", "name"]))


@click.group("carrier")
def carrier_group() -> None:
    """Shipping lines."""


@carrier_group.command("add")
@click.option("--code", required=True)
@click.option("--name", required=True)
@click.option("--actor", required=True)
@click.pass_obj
def carrier_add(runtime: Runtime, code: str, name: str, actor: str) -> None:
    """Register a carrier."""
    record = register_carrier(runtime.open(), actor=actor, code=code, name=name)
    emit(record, as_json=runtime.as_json, text=table([record], ["code", "name"]))


@carrier_group.command("list")
@click.pass_obj
def carrier_list(runtime: Runtime) -> None:
    """List carriers."""
    rows = organisation.list_carriers(runtime.open().connection)
    emit(rows, as_json=runtime.as_json, text=table(rows, ["code", "name"]))
