"""Importing a desk's data from files: moves, customers, tariffs and receipts.

Setup and the month's gate log arrive as CSV, and each import reports what landed
and what was refused. They are their own module so the exports and the backup
commands are not read through eight near-identical bodies.
"""

from __future__ import annotations

from pathlib import Path

import click

from demurly.cli.main import Runtime
from demurly.cli.render import emit
from demurly.domain.bank_import import import_payments
from demurly.domain.csv_io import (
    ImportReport,
    import_bookings,
    import_carriers,
    import_containers,
    import_customers,
    import_locations,
    import_moves,
    import_tariffs,
)


def _import_and_report(runtime: Runtime, report: ImportReport) -> None:
    """Print what an import accepted, and fail the command when a row was refused."""
    emit(
        report.as_dict(),
        as_json=runtime.as_json,
        text=f"accepted\t{report.accepted}\nrejected\t{len(report.rejected)}",
    )
    if not report.ok:
        raise SystemExit(1)


@click.group("import")
def import_group() -> None:
    """Import operational data from files."""


@import_group.command("moves")
@click.option("--file", "path", type=click.Path(path_type=Path, exists=True), required=True)
@click.option("--actor", required=True, help="Who is performing the import.")
@click.pass_obj
def import_moves_command(runtime: Runtime, path: Path, actor: str) -> None:
    """Import equipment moves from a CSV file."""
    report = import_moves(runtime.open(), actor=actor, path=path)
    emit(
        report.as_dict(),
        as_json=runtime.as_json,
        text=f"accepted\t{report.accepted}\nrejected\t{len(report.rejected)}",
    )
    if not report.ok:
        raise SystemExit(1)


def _emit_import(runtime: Runtime, report: ImportReport) -> None:
    """Print an import report and fail the command when any row was refused."""
    lines = [f"accepted\t{report.accepted}", f"rejected\t{len(report.rejected)}"]
    for item in report.rejected:
        lines.append(f"line {item['line']}\t{item['code']}\t{item['detail']}")
    emit(report.as_dict(), as_json=runtime.as_json, text="\n".join(lines))
    if not report.ok:
        raise SystemExit(1)


@import_group.command("customers")
@click.option("--file", "path", type=click.Path(path_type=Path, exists=True), required=True)
@click.option("--actor", required=True)
@click.pass_obj
def import_customers_command(runtime: Runtime, path: Path, actor: str) -> None:
    """Onboard customers from a CSV of code, name and terms."""
    _emit_import(runtime, import_customers(runtime.open(), actor=actor, path=path))


@import_group.command("locations")
@click.option("--file", "path", type=click.Path(exists=True, path_type=Path), required=True)
@click.option("--actor", required=True)
@click.pass_obj
def import_locations_command(runtime: Runtime, path: Path, actor: str) -> None:
    """Import ports, depots and warehouses from a CSV."""
    _import_and_report(runtime, import_locations(runtime.open(), actor=actor, path=path))


@import_group.command("carriers")
@click.option("--file", "path", type=click.Path(exists=True, path_type=Path), required=True)
@click.option("--actor", required=True)
@click.pass_obj
def import_carriers_command(runtime: Runtime, path: Path, actor: str) -> None:
    """Import shipping lines from a CSV."""
    _import_and_report(runtime, import_carriers(runtime.open(), actor=actor, path=path))


@import_group.command("tariffs")
@click.option("--file", "path", type=click.Path(exists=True, path_type=Path), required=True)
@click.option("--actor", required=True, help="Who is setting the rates.")
@click.pass_obj
def import_tariffs_command(runtime: Runtime, path: Path, actor: str) -> None:
    """Import a carrier rate card from a CSV."""
    report = import_tariffs(runtime.open(), actor=actor, path=path)
    emit(
        report.as_dict(),
        as_json=runtime.as_json,
        text=f"accepted\t{report.accepted}\nrejected\t{len(report.rejected)}",
    )
    if not report.ok:
        raise SystemExit(1)


@import_group.command("bookings")
@click.option("--file", "path", type=click.Path(exists=True, path_type=Path), required=True)
@click.option("--actor", required=True, help="Who is opening the bookings.")
@click.pass_obj
def import_bookings_command(runtime: Runtime, path: Path, actor: str) -> None:
    """Import bookings from a CSV."""
    report = import_bookings(runtime.open(), actor=actor, path=path)
    emit(
        report.as_dict(),
        as_json=runtime.as_json,
        text=f"accepted\t{report.accepted}\nrejected\t{len(report.rejected)}",
    )
    if not report.ok:
        raise SystemExit(1)


@import_group.command("payments")
@click.option("--file", "path", type=click.Path(exists=True, path_type=Path), required=True)
@click.option("--actor", required=True, help="Who is keying the receipts.")
@click.pass_obj
def import_payments_command(runtime: Runtime, path: Path, actor: str) -> None:
    """Import payments from a bank export."""
    report = import_payments(runtime.open(), actor=actor, path=path)
    emit(
        report.as_dict(),
        as_json=runtime.as_json,
        text=f"accepted\t{report.accepted}\nrejected\t{len(report.rejected)}",
    )
    if not report.ok:
        raise SystemExit(1)


@import_group.command("containers")
@click.option("--file", "path", type=click.Path(path_type=Path, exists=True), required=True)
@click.option("--actor", required=True)
@click.pass_obj
def import_containers_command(runtime: Runtime, path: Path, actor: str) -> None:
    """Register a fleet from a CSV of number, type and carrier."""
    _emit_import(runtime, import_containers(runtime.open(), actor=actor, path=path))


COMMANDS = (import_group,)
