"""The operational reports: what the equipment did, and the money nobody applied.

These read the clock and the cash rather than the customer book, so they live
apart from the credit desk's reports even though the same group carries them.
"""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import as_of_option, customer_option
from demurly.cli.render import emit, table
from demurly.domain import credit_reporting, reporting
from demurly.domain.money import parse_cents


@click.command("operations")
@as_of_option
@click.pass_obj
def report_operations(runtime: Runtime, as_of: str | None) -> None:
    """Containers, open clocks, clock statistics and carrier exposure."""
    payload = reporting.operations(runtime.open(), as_of=as_of or reporting.today().isoformat())
    text = (
        table(payload["containers"], ["status", "count"])
        + "\nopen clocks\n"
        + table(payload["open_clocks"], ["container", "booking", "last_move", "since", "days_open"])
        + "\nclocks\n"
        + table(
            payload["clocks"],
            ["charge_kind", "periods", "average_elapsed_days", "average_billable_days", "amount"],
        )
        + "\nexposure\n"
        + table(payload["exposure"], ["carrier", "periods", "amount"])
    )
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("utilisation")
@click.pass_obj
def report_utilisation(runtime: Runtime) -> None:
    """Equipment days and TEU-days per carrier."""
    payload = reporting.utilisation(runtime.open())
    emit(
        payload,
        as_json=runtime.as_json,
        text=table(
            payload["carriers"],
            [
                "carrier",
                "containers",
                "teu",
                "periods",
                "elapsed_days",
                "billable_days",
                "free_time_share_pct",
                "teu_days",
            ],
        ),
    )


@click.command("credits")
@click.option("--as-of", "as_of", default=None, help="Day the age is counted to.")
@customer_option
@click.option("--min-days", "min_days", default=None, type=int, help="Only money held this long.")
@click.option(
    "--min-amount", "min_amount", default="0.00", show_default=True, help="Only bigger ones."
)
@click.option(
    "--by-segment",
    "by_segment",
    is_flag=True,
    help="Roll the money held on account up by segment.",
)
@click.option(
    "--by-method",
    "by_method",
    is_flag=True,
    help="Roll the money held up by how it arrived.",
)
@click.pass_obj
def report_credits(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    min_days: int | None,
    min_amount: str,
    by_segment: bool,
    by_method: bool,
) -> None:
    """Receipts holding money not yet put against an invoice."""
    payload = credit_reporting.unapplied_credits(
        runtime.open(),
        as_of=as_of,
        customer_code=customer_code,
        min_days=min_days,
        min_amount_cents=parse_cents(min_amount, field="min_amount"),
    )
    text = table(
        payload["credits"],
        ["payment", "customer", "received_on", "reference", "remaining", "days_held"],
    )
    text += "\n" + table(payload["ageing"], ["bucket", "credits", "amount"])
    if by_method:
        text += "\n" + table(payload["by_method"], ["method", "credits", "amount", "oldest_days"])
    elif by_segment:
        text += "\n" + table(payload["by_segment"], ["segment", "amount"])
    else:
        text += "\n" + table(payload["customers"], ["customer", "credits", "amount", "oldest_days"])
    text += f"\ntotal\t{payload['total']}"
    emit(payload, as_json=runtime.as_json, text=text)


COMMANDS: tuple[click.Command, ...] = (
    report_operations,
    report_utilisation,
    report_credits,
)
