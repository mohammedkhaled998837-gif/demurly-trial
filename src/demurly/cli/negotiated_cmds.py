"""The tariffs negotiated with one customer, against the carrier's own.

A customer rate is the carrier's table with its own free days and tiers, so it
gets its own commands and its own module. The tariff group attaches them.
"""

from __future__ import annotations

from pathlib import Path

import click

from demurly.cli.main import Runtime
from demurly.cli.options import charge_kind_option
from demurly.cli.render import emit, table
from demurly.cli.tier_input import read_tiers, tariff_line
from demurly.domain.negotiated import (
    register_customer_tariff,
    retire_customer_tariff,
    revise_customer_tariff,
)
from demurly.specs.enums import ChargeKind, DayBasis
from demurly.store import customer_tariffs, tariff_terms


@click.command("negotiate")
@click.option("--customer", "customer_code", required=True)
@click.option("--type", "type_code", required=True)
@charge_kind_option
@click.option("--free-days", required=True, type=int)
@click.option("--basis", required=True, type=click.Choice([item.value for item in DayBasis]))
@click.option("--tiers", "tiers_inline", default=None, help="Tier table as inline JSON.")
@click.option("--tiers-file", type=click.Path(path_type=Path, exists=True), default=None)
@click.option(
    "--from",
    "effective_on",
    default=None,
    help="Only for clocks that start on this day or later. Every unbilled clock if left out.",
)
@click.option("--actor", required=True)
@click.pass_obj
def tariff_negotiate(
    runtime: Runtime,
    customer_code: str,
    type_code: str,
    kind: str,
    free_days: int,
    basis: str,
    tiers_inline: str | None,
    tiers_file: Path | None,
    effective_on: str | None,
    actor: str,
) -> None:
    """Agree negotiated terms with one customer, overriding the published table."""
    record = register_customer_tariff(
        runtime.open(),
        actor=actor,
        customer_code=customer_code,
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


@click.command("renegotiate")
@click.option("--customer", "customer_code", required=True)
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
def tariff_renegotiate(
    runtime: Runtime,
    customer_code: str,
    type_code: str,
    kind: str,
    free_days: int,
    basis: str,
    tiers_inline: str | None,
    tiers_file: Path | None,
    effective_on: str | None,
    actor: str,
) -> None:
    """Replace the terms of negotiated tariff that already exists."""
    record = revise_customer_tariff(
        runtime.open(),
        actor=actor,
        customer_code=customer_code,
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


@click.command("retire")
@click.option("--customer", "customer_code", required=True)
@click.option("--type", "type_code", required=True)
@charge_kind_option
@click.option(
    "--from",
    "effective_on",
    default=None,
    help="First day of the published terms, today if left out. Earlier clocks keep the old ones.",
)
@click.option("--actor", required=True)
@click.pass_obj
def tariff_retire(
    runtime: Runtime,
    customer_code: str,
    type_code: str,
    kind: str,
    effective_on: str | None,
    actor: str,
) -> None:
    """Retire negotiated terms so the published table prices the booking again."""
    record = retire_customer_tariff(
        runtime.open(),
        actor=actor,
        customer_code=customer_code,
        type_code=type_code,
        kind=ChargeKind.parse(kind, field="kind"),
        effective_on=effective_on,
    )
    emit(
        record,
        as_json=runtime.as_json,
        text=f"{record['customer_code']}\t{record['type_code']}\t{record['charge_kind']}\t"
        f"retired\tfrom {record['from']}",
    )


@click.command("negotiated")
@click.option("--all", "everything", is_flag=True, help="Also prices that are over.")
@click.pass_obj
def tariff_negotiated(runtime: Runtime, everything: bool) -> None:
    """Today's negotiated tariffs and the ones agreed ahead, each with the days it counts."""
    conn = runtime.open().connection
    rows = tariff_terms.price_list(
        conn,
        tariff_terms.CUSTOMER,
        customer_tariffs.list_customer_tariffs(conn),
        everything=everything,
    )
    emit(
        rows,
        as_json=runtime.as_json,
        text=table(
            rows,
            [
                "id",
                "customer_code",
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


COMMANDS: tuple[click.Command, ...] = (
    tariff_negotiate,
    tariff_renegotiate,
    tariff_retire,
    tariff_negotiated,
)
