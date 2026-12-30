"""The credit desk's exports: the review, the stops, the calls and the gaps.

Four files that a controller prints and works from, kept apart from the accounting
exports so the two families can grow without one file carrying both.
"""

from __future__ import annotations

from pathlib import Path

import click

from demurly.cli.main import Runtime
from demurly.cli.transfer_cmds import _export_and_report
from demurly.domain.csv_export_credit import (
    export_call_list,
    export_credit_holds,
    export_credit_review,
    export_segments,
    export_shortfalls,
    export_terms_drift,
)
from demurly.domain.csv_export_registers import (
    export_cheque_bounces,
    export_cheques,
    export_dunning,
    export_follow_ups,
    export_instalments,
    export_plan_losses,
)
from demurly.domain.money import cents_of


def register(group: click.Group) -> None:
    """Attach the credit exports to the export group."""
    for command in (
        export_credit_review_command,
        export_credit_holds_command,
        export_call_list_command,
        export_dunning_command,
        export_terms_drift_command,
        export_follow_ups_command,
        export_segments_command,
        export_shortfalls_command,
        export_instalments_command,
        export_cheques_command,
        export_plan_losses_command,
        export_cheque_bounces_command,
    ):
        group.add_command(command)


@click.command("credit-review")
@click.option("--as-of", "as_of", required=True)
@click.option("--customer", "customer_code", default=None, help="One customer only.")
@click.option(
    "--only",
    "only",
    default=None,
    type=click.Choice(("hold", "watch", "ok")),
    help="Write only the accounts with this verdict.",
)
@click.option(
    "--by-segment",
    "by_segment",
    is_flag=True,
    help="Write the verdicts counted per segment instead of one line per account.",
)
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_credit_review_command(
    runtime: Runtime,
    as_of: str,
    customer_code: str | None,
    only: str | None,
    by_segment: bool,
    path: Path,
) -> None:
    """Export the credit review, one line per account, as CSV."""
    try:
        result = export_credit_review(
            runtime.open(),
            path=path,
            as_of=as_of,
            customer_code=customer_code,
            only=only,
            by_segment=by_segment,
        )
    except ValueError as error:
        raise click.ClickException(str(error)) from error
    _export_and_report(runtime, result)


@click.command("credit-holds")
@click.option("--customer", "customer_code", default=None, help="One customer only.")
@click.option("--all", "all_holds", is_flag=True, help="Include the holds already lifted.")
@click.option(
    "--stale",
    "stale_days",
    default=None,
    type=int,
    help="Only the stops that have stood this many days or more.",
)
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_credit_holds_command(
    runtime: Runtime,
    customer_code: str | None,
    all_holds: bool,
    stale_days: int | None,
    path: Path,
) -> None:
    """Export the credit hold register as CSV."""
    _export_and_report(
        runtime,
        export_credit_holds(
            runtime.open(),
            path=path,
            open_only=not all_holds,
            customer_code=customer_code,
            stale_days=stale_days,
        ),
    )


@click.command("call-list")
@click.option("--as-of", "as_of", required=True)
@click.option("--customer", "customer_code", default=None, help="One customer only.")
@click.option("--limit", default=20, show_default=True, type=int)
@click.option("--min-amount", "min_amount", default="0.00", show_default=True)
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_call_list_command(
    runtime: Runtime,
    as_of: str,
    customer_code: str | None,
    limit: int,
    min_amount: str,
    path: Path,
) -> None:
    """Export the day's calls, worst first, as CSV."""

    _export_and_report(
        runtime,
        export_call_list(
            runtime.open(),
            path=path,
            as_of=as_of,
            limit=limit,
            customer_code=customer_code,
            min_amount_cents=cents_of(min_amount),
        ),
    )


@click.command("terms-drift")
@click.option("--segment", "segment", default=None, help="One segment only.")
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_terms_drift_command(runtime: Runtime, segment: str | None, path: Path) -> None:
    """Export the accounts that drifted from their trade's terms."""
    _export_and_report(runtime, export_terms_drift(runtime.open(), path=path, segment=segment))


@click.command("follow-ups")
@click.option("--as-of", "as_of", required=True)
@click.option("--customer", "customer_code", default=None, help="One customer only.")
@click.option("--include-future", "include_future", is_flag=True)
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_follow_ups_command(
    runtime: Runtime,
    as_of: str,
    customer_code: str | None,
    include_future: bool,
    path: Path,
) -> None:
    """Export the chase follow-ups as CSV, soonest first."""
    _export_and_report(
        runtime,
        export_follow_ups(
            runtime.open(),
            path=path,
            as_of=as_of,
            customer_code=customer_code,
            include_future=include_future,
        ),
    )


@click.command("dunning")
@click.option(
    "--include-planned",
    "include_planned",
    is_flag=True,
    help="Chase the invoices on a plan the customer is keeping.",
)
@click.option("--as-of", "as_of", required=True)
@click.option("--customer", "customer_code", default=None, help="One customer only.")
@click.option("--min-days", "min_days", default=1, show_default=True, type=int)
@click.option("--quiet-days", "quiet_days", default=0, show_default=True, type=int)
@click.option("--skip-stopped", "skip_stopped", is_flag=True)
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_dunning_command(
    runtime: Runtime,
    as_of: str,
    customer_code: str | None,
    min_days: int,
    quiet_days: int,
    skip_stopped: bool,
    path: Path,
    include_planned: bool,
) -> None:
    """Export the dunning run as CSV, worst first."""
    _export_and_report(
        runtime,
        export_dunning(
            runtime.open(),
            path=path,
            as_of=as_of,
            min_days=min_days,
            customer_code=customer_code,
            quiet_days=quiet_days,
            include_stopped=not skip_stopped,
            include_planned=include_planned,
        ),
    )


@click.command("segments")
@click.option("--as-of", "as_of", required=True)
@click.option("--days", default=90, show_default=True, type=int, help="The DSO window.")
@click.option("--min-accounts", "min_accounts", default=0, show_default=True, type=int)
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_segments_command(
    runtime: Runtime, as_of: str, days: int, min_accounts: int, path: Path
) -> None:
    """Export the book by segment as CSV."""
    _export_and_report(
        runtime,
        export_segments(
            runtime.open(),
            path=path,
            as_of=as_of,
            days=days,
            min_accounts=min_accounts,
        ),
    )


@click.command("shortfalls")
@click.option("--as-of", "as_of", required=True)
@click.option("--customer", "customer_code", default=None, help="One customer only.")
@click.option("--min-amount", "min_amount", default="0.00", show_default=True)
@click.option("--min-days", "min_days", default=0, show_default=True, type=int)
@click.option(
    "--by-segment",
    "by_segment",
    is_flag=True,
    help="Write the gaps per segment instead of per invoice.",
)
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_shortfalls_command(
    runtime: Runtime,
    as_of: str,
    customer_code: str | None,
    min_amount: str,
    min_days: int,
    by_segment: bool,
    path: Path,
) -> None:
    """Export the part-paid invoices, biggest gap first, as CSV."""

    _export_and_report(
        runtime,
        export_shortfalls(
            runtime.open(),
            path=path,
            as_of=as_of,
            customer_code=customer_code,
            min_amount_cents=cents_of(min_amount),
            min_days=min_days,
            by_segment=by_segment,
        ),
    )


@click.command("instalments")
@click.option("--as-of", "as_of", required=True)
@click.option("--customer", "customer_code", default=None, help="One customer only.")
@click.option("--all", "all_plans", is_flag=True, help="Include the cancelled plans.")
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_instalments_command(
    runtime: Runtime, as_of: str, customer_code: str | None, all_plans: bool, path: Path
) -> None:
    """Export every part of every plan as a CSV, soonest due first."""
    _export_and_report(
        runtime,
        export_instalments(
            runtime.open(),
            path=path,
            as_of=as_of,
            customer_code=customer_code,
            open_only=not all_plans,
        ),
    )


@click.command("cheques")
@click.option("--as-of", "as_of", required=True)
@click.option("--customer", "customer_code", default=None, help="One customer only.")
@click.option(
    "--status",
    "status",
    default=None,
    type=click.Choice(("held", "cleared", "bounced", "cancelled")),
)
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_cheques_command(
    runtime: Runtime, as_of: str, customer_code: str | None, status: str | None, path: Path
) -> None:
    """Export the cheque drawer as a CSV, soonest due first."""
    _export_and_report(
        runtime,
        export_cheques(
            runtime.open(), path=path, as_of=as_of, customer_code=customer_code, status=status
        ),
    )


@click.command("plan-losses")
@click.option(
    "--since", "since", default=None, help="Only the plans cancelled on or after this day."
)
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_plan_losses_command(runtime: Runtime, since: str | None, path: Path) -> None:
    """Export the cancelled plans as a CSV, newest first."""
    _export_and_report(runtime, export_plan_losses(runtime.open(), path=path, since=since))


@click.command("cheque-bounces")
@click.option(
    "--since", "since", default=None, help="Only the cheques returned on or after this day."
)
@click.option("--min-count", "min_count", default=1, show_default=True, type=int)
@click.option("--file", "path", type=click.Path(path_type=Path, dir_okay=False), required=True)
@click.pass_obj
def export_cheque_bounces_command(
    runtime: Runtime, since: str | None, min_count: int, path: Path
) -> None:
    """Export the returned cheques as a CSV, newest first."""
    _export_and_report(
        runtime,
        export_cheque_bounces(runtime.open(), path=path, since=since, min_count=min_count),
    )
