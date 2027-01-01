"""Commands for tariffs and the charge clocks they price."""

from __future__ import annotations

from pathlib import Path

import click

from demurly.cli.main import Runtime
from demurly.cli.negotiated_cmds import COMMANDS as NEGOTIATED_COMMANDS
from demurly.cli.options import charge_kind_option
from demurly.cli.render import emit, table
from demurly.cli.tier_input import read_tiers, tariff_line
from demurly.domain.tariff_admin import register_tariff, revise_tariff
from demurly.specs.enums import ChargeKind, DayBasis
from demurly.store import tariff_terms, tariffs


def register(group: click.Group) -> None:
    """Attach the tariff commands to the root group."""
    for command in NEGOTIATED_COMMANDS:
        tariff_group.add_command(command)
    group.add_command(tariff_group)


@click.group("tariff")
def tariff_group() -> None:
    """Per-diem tariffs: free days, day basis and tier tables."""


@tariff_group.command("add")
@click.option("--carrier", "carrier_code", required=True)
@click.option("--type", "type_code", required=True)
@charge_kind_option
@click.option("--free-days", required=True, type=int)
@click.option("--basis", required=True, type=click.Choice([item.value for item in DayBasis]))
@click.option("--tiers", "tiers_inline", default=None, help="Tier table as inline JSON.")
@click.option("--tiers-file", type=click.Path(path_type=Path, exists=True), default=None)
@click.option("--actor", required=True)
@click.pass_obj
def tariff_add(
    runtime: Runtime,
    carrier_code: str,
    type_code: str,
    kind: str,
    free_days: int,
    basis: str,
    tiers_inline: str | None,
    tiers_file: Path | None,
    actor: str,
) -> None:
    """Register a tariff."""
    record = register_tariff(
        runtime.open(),
        actor=actor,
        carrier_code=carrier_code,
        type_code=type_code,
        kind=ChargeKind.parse(kind, field="kind"),
        free_days=free_days,
        day_basis=DayBasis.parse(basis, field="basis"),
        tiers=read_tiers(tiers_file, tiers_inline),
    )
    emit(
        record,
        as_json=runtime.as_json,
        text=tariff_line(record),
    )


@tariff_group.command("revise")
@click.option("--carrier", "carrier_code", required=True)
@click.option("--type", "type_code", required=True)
@charge_kind_option
@click.option("--free-days", required=True, type=int)
@click.option("--basis", required=True, type=click.Choice([item.value for item in DayBasis]))
@click.option("--tiers", "tiers_inline", default=None)
@click.option("--tiers-file", type=click.Path(path_type=Path, exists=True), default=None)
@click.option(
    "--from",
    "effective_on",
    default=None,
    help="First day of the new terms, today if left out. Earlier clocks keep the old ones.",
)
@click.option("--actor", required=True)
@click.pass_obj
def tariff_revise(
    runtime: Runtime,
    carrier_code: str,
    type_code: str,
    kind: str,
    free_days: int,
    basis: str,
    tiers_inline: str | None,
    tiers_file: Path | None,
    effective_on: str | None,
    actor: str,
) -> None:
    """Replace the terms of an existing tariff."""
    record = revise_tariff(
        runtime.open(),
        actor=actor,
        carrier_code=carrier_code,
        type_code=type_code,
        kind=ChargeKind.parse(kind, field="kind"),
        free_days=free_days,
        day_basis=DayBasis.parse(basis, field="basis"),
        tiers=read_tiers(tiers_file, tiers_inline),
        effective_on=effective_on,
    )
    emit(
        record,
        as_json=runtime.as_json,
        text=tariff_line(record),
    )


@tariff_group.command("list")
@click.option("--all", "everything", is_flag=True, help="Also prices that are over.")
@click.pass_obj
def tariff_list(runtime: Runtime, everything: bool) -> None:
    """Today's tariffs and the ones agreed ahead, each with the days it counts."""
    conn = runtime.open().connection
    rows = tariff_terms.price_list(
        conn, tariff_terms.CARRIER, tariffs.list_tariffs(conn), everything=everything
    )
    emit(
        rows,
        as_json=runtime.as_json,
        text=table(
            rows,
            [
                "id",
                "carrier_code",
                "type_code",
                "charge_kind",
                "status",
                "valid_from",
                "valid_to",
                "free_days",
                "day_basis",
                "tiers_json",
            ],
        ),
    )
