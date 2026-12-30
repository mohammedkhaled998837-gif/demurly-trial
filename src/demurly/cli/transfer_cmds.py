"""Moving data in and out: imports, exports, backup and restore.

These are the commands a desk runs at setup and at month end, and they are one
module of their own so the administrative commands stay readable.
"""

from __future__ import annotations

from pathlib import Path

import click

from demurly.cli.import_cmds import COMMANDS as IMPORT_COMMANDS
from demurly.cli.main import Runtime
from demurly.cli.render import emit
from demurly.domain.csv_export import (
    export_ageing,
    export_collections,
    export_dso,
    export_interest,
    export_invoices,
    export_periods,
    export_provision,
)
from demurly.domain.csv_export_accounting import export_pack, export_statement, export_vat
from demurly.domain.csv_export_desk import (
    export_cashflow,
    export_disputes,
    export_held,
    export_promises,
)
from demurly.domain.csv_io import (
    ImportReport,
)
from demurly.domain.importexport import export_backup, restore_backup
from demurly.domain.money import format_cents
from demurly.domain.register_export import export_bookings, export_containers, export_customers


def _export_and_report(runtime: Runtime, result: dict[str, object]) -> None:
    """Print what an export wrote."""
    emit(
        result,
        as_json=runtime.as_json,
        text=f"path\t{result['path']}\nrows\t{result['rows']}",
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


@click.group("backup")
def backup_group() -> None:
    """Create and restore verified backups."""


@backup_group.command("create")
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def backup_create(runtime: Runtime, path: Path) -> None:
    """Write a verified zip backup of the ledger."""
    result = export_backup(runtime.open(), path=path)
    emit(
        result,
        as_json=runtime.as_json,
        text=f"written\t{result['path']}\nsha256\t{result['sha256']}",
    )


@click.command("restore")
@click.option("--file", "path", type=click.Path(path_type=Path, exists=True), required=True)
@click.option("--db", "target", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def restore(runtime: Runtime, path: Path, target: Path) -> None:
    """Verify a backup and restore it into a new ledger path."""
    result = restore_backup(backup_path=path, target_path=target)
    emit(
        result,
        as_json=runtime.as_json,
        text=f"restored\t{result['path']}\nschema\t{result['schema_version']}",
    )


@click.group("export")
def export_group() -> None:
    """Hand data to the accounting system."""


@export_group.command("periods")
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.option("--customer", "customer_code", default=None)
@click.pass_obj
def export_periods_command(runtime: Runtime, path: Path, customer_code: str | None) -> None:
    """Write charge periods as a CSV file."""
    result = export_periods(runtime.open(), path=path, customer_code=customer_code)
    emit(
        result,
        as_json=runtime.as_json,
        text=f"written\t{result['path']}\nrows\t{result['rows']}",
    )


@export_group.command("invoices")
@click.option("--customer", "customer_code", default=None)
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_invoices_command(runtime: Runtime, customer_code: str | None, path: Path) -> None:
    """Write the invoice register, with every settlement column, as a CSV."""
    result = export_invoices(runtime.open(), path=path, customer_code=customer_code)
    emit(
        result,
        as_json=runtime.as_json,
        text=f"written\t{result['path']}\nrows\t{result['rows']}",
    )


@export_group.command("containers")
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_containers_command(runtime: Runtime, path: Path) -> None:
    """Write the fleet in the shape the import reads."""
    _export_and_report(runtime, export_containers(runtime.open(), path=path))


@export_group.command("bookings")
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_bookings_command(runtime: Runtime, path: Path) -> None:
    """Write the booking register in the shape the import reads."""
    _export_and_report(runtime, export_bookings(runtime.open(), path=path))


@export_group.command("customers")
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_customers_command(runtime: Runtime, path: Path) -> None:
    """Write the customer book as the CSV the import reads."""
    result = export_customers(runtime.open(), path=path)
    emit(
        result,
        as_json=runtime.as_json,
        text=f"path\t{result['path']}\nrows\t{result['rows']}",
    )


@export_group.command("vat")
@click.option("--from", "start_on", required=True)
@click.option("--to", "end_on", required=True)
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_vat_command(runtime: Runtime, path: Path, start_on: str, end_on: str) -> None:
    """Write the output-VAT return for a window as CSV."""
    result = export_vat(runtime.open(), path=path, start_on=start_on, end_on=end_on)
    emit(
        result,
        as_json=runtime.as_json,
        text=f"path\t{result['path']}\nrows\t{result['rows']}\ntotal_vat\t{result['total_vat']}",
    )


@export_group.command("pack")
@click.option("--month", required=True, help="Calendar month as YYYY-MM.")
@click.option("--compare", is_flag=True, help="Add the change from the month before.")
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_pack_command(runtime: Runtime, month: str, compare: bool, path: Path) -> None:
    """Export the month-end pack as a flat CSV."""
    _export_and_report(
        runtime, export_pack(runtime.open(), path=path, month=month, compare=compare)
    )


@export_group.command("ageing")
@click.option("--as-of", "as_of", required=True)
@click.option("--customer", "customer_code", default=None, help="One customer only.")
@click.option(
    "--by-segment",
    "by_segment",
    is_flag=True,
    help="Write the rollup per segment instead of per account.",
)
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_ageing_command(
    runtime: Runtime,
    as_of: str,
    customer_code: str | None,
    by_segment: bool,
    path: Path,
) -> None:
    """Export the receivable ageing as CSV."""
    _export_and_report(
        runtime,
        export_ageing(
            runtime.open(),
            path=path,
            as_of=as_of,
            customer_code=customer_code,
            by_segment=by_segment,
        ),
    )


@export_group.command("provision")
@click.option("--as-of", "as_of", required=True)
@click.option("--customer", "customer_code", default=None, help="One customer only.")
@click.option("--rates", "rates", default=None, help="Four percentages, one per bucket.")
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_provision_command(
    runtime: Runtime, as_of: str, customer_code: str | None, rates: str | None, path: Path
) -> None:
    """Export the doubtful-debt allowance as CSV."""
    _export_and_report(
        runtime,
        export_provision(
            runtime.open(), path=path, as_of=as_of, customer_code=customer_code, rates=rates
        ),
    )


@export_group.command("collections")
@click.option("--as-of", "as_of", required=True)
@click.option("--months", default=6, show_default=True, type=int)
@click.option("--customer", "customer_code", default=None, help="One customer only.")
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_collections_command(
    runtime: Runtime, as_of: str, months: int, customer_code: str | None, path: Path
) -> None:
    """Export the month-by-month collection table as CSV."""
    _export_and_report(
        runtime,
        export_collections(
            runtime.open(),
            path=path,
            as_of=as_of,
            months=months,
            customer_code=customer_code,
        ),
    )


@export_group.command("interest")
@click.option("--as-of", "as_of", required=True)
@click.option("--rate", "rate", default=None, help="Annual rate as a percentage.")
@click.option("--customer", "customer_code", default=None, help="One customer only.")
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_interest_command(
    runtime: Runtime, as_of: str, rate: str | None, customer_code: str | None, path: Path
) -> None:
    """Export the per-customer interest table as CSV."""
    _export_and_report(
        runtime,
        export_interest(
            runtime.open(),
            path=path,
            as_of=as_of,
            rate=rate,
            customer_code=customer_code,
        ),
    )


@export_group.command("dso")
@click.option("--as-of", "as_of", required=True)
@click.option("--days", default=90, show_default=True, type=int)
@click.option("--customer", "customer_code", default=None, help="One customer only.")
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_dso_command(
    runtime: Runtime, as_of: str, days: int, customer_code: str | None, path: Path
) -> None:
    """Export the days-sales-outstanding table as CSV."""
    _export_and_report(
        runtime,
        export_dso(runtime.open(), path=path, as_of=as_of, days=days, customer_code=customer_code),
    )


@export_group.command("promises")
@click.option("--customer", "customer_code", default=None, help="One customer only.")
@click.option("--all", "include_settled", is_flag=True, help="Include kept and broken ones.")
@click.option(
    "--due-within", "due_within", default=None, type=int, help="Only promises due in N days."
)
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_promises_command(
    runtime: Runtime,
    customer_code: str | None,
    include_settled: bool,
    due_within: int | None,
    path: Path,
) -> None:
    """Export the promises a customer made as CSV."""
    _export_and_report(
        runtime,
        export_promises(
            runtime.open(),
            path=path,
            open_only=not include_settled,
            customer_code=customer_code,
            due_within=due_within,
        ),
    )


@export_group.command("accrual")
@click.option("--as-of", "as_of", required=True)
@click.option("--customer", "customer_code", default=None, help="One customer only.")
@click.option(
    "--kind",
    "kind",
    default=None,
    type=click.Choice(("demurrage", "detention")),
    help="One clock kind only.",
)
@click.option("--min-days", "min_days", default=0, show_default=True, type=int)
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_accrual_command(
    runtime: Runtime,
    as_of: str,
    customer_code: str | None,
    kind: str | None,
    min_days: int,
    path: Path,
) -> None:
    """Export the clocks still running, biggest first, as CSV."""
    from demurly.domain.csv_export_registers import export_accrual

    _export_and_report(
        runtime,
        export_accrual(
            runtime.open(),
            path=path,
            as_of=as_of,
            customer_code=customer_code,
            kind=kind,
            min_days=min_days,
        ),
    )


@export_group.command("cashflow")
@click.option("--as-of", "as_of", required=True)
@click.option("--weeks", default=8, show_default=True, type=int)
@click.option("--customer", "customer_code", default=None, help="One customer only.")
@click.option(
    "--plans",
    "with_plans",
    is_flag=True,
    help="Put the parts of a plan in the weeks they are due.",
)
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_cashflow_command(
    runtime: Runtime,
    as_of: str,
    weeks: int,
    customer_code: str | None,
    with_plans: bool,
    path: Path,
) -> None:
    """Export the week-by-week money plan as CSV."""
    _export_and_report(
        runtime,
        export_cashflow(
            runtime.open(),
            path=path,
            as_of=as_of,
            weeks=weeks,
            customer_code=customer_code,
            with_plans=with_plans,
        ),
    )


@export_group.command("disputes")
@click.option("--as-of", "as_of", required=True)
@click.option("--customer", "customer_code", default=None, help="One customer only.")
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_disputes_command(
    runtime: Runtime, as_of: str, customer_code: str | None, path: Path
) -> None:
    """Export the open disputes as CSV, with the money each one is holding."""
    _export_and_report(
        runtime,
        export_disputes(runtime.open(), path=path, as_of=as_of, customer_code=customer_code),
    )


@export_group.command("held")
@click.option("--as-of", "as_of", required=True)
@click.option("--customer", "customer_code", default=None, help="One customer only.")
@click.option("--min-days", "min_days", default=0, show_default=True, help="Only older disputes.")
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_held_command(
    runtime: Runtime, as_of: str, customer_code: str | None, min_days: int, path: Path
) -> None:
    """Export the money open disputes are holding as CSV."""
    _export_and_report(
        runtime,
        export_held(
            runtime.open(),
            path=path,
            as_of=as_of,
            customer_code=customer_code,
            min_days=min_days,
        ),
    )


@export_group.command("statement")
@click.option("--customer", "customer_code", required=True)
@click.option("--as-of", "as_of", required=True)
@click.option("--from", "start_on", default=None, help="First issue date of a window.")
@click.option("--to", "end_on", default=None, help="Last issue date of a window.")
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_statement_command(
    runtime: Runtime,
    customer_code: str,
    as_of: str,
    start_on: str | None,
    end_on: str | None,
    path: Path,
) -> None:
    """Export one customer's statement as CSV, open invoices or a window of them."""
    result = export_statement(
        runtime.open(),
        path=path,
        customer_code=customer_code,
        as_of=as_of,
        start_on=start_on,
        end_on=end_on,
    )
    emit(
        result,
        as_json=runtime.as_json,
        text=f"written\t{result['path']}\nrows\t{result['rows']}"
        f"\noutstanding\t{format_cents(int(result['outstanding_cents']))}",
    )


def register(group: click.Group) -> None:
    """Attach the transfer commands, and the imports that fill a desk."""
    for command in IMPORT_COMMANDS:
        group.add_command(command)
    group.add_command(export_group)
    from demurly.cli import credit_export_cmds

    credit_export_cmds.register(export_group)
    group.add_command(backup_group)
    group.add_command(restore)
