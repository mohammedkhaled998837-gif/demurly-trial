"""The two reports an accountant asks for: output VAT and accrued interest.

They are their own module because they are read by someone outside the desk, and
because both are asked for a window or a day rather than for "now".
"""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import customer_option
from demurly.cli.render import emit, filters, table
from demurly.domain import interest, reporting
from demurly.domain.money import parse_basis_points


@click.command("vat")
@customer_option
@click.option("--from", "start_on", required=True, help="First day of the window.")
@click.option("--to", "end_on", required=True, help="Last day of the window.")
@click.option(
    "--by-customer",
    "by_customer",
    is_flag=True,
    help="Show the customer list an EC sales list needs.",
)
@click.option(
    "--by-segment",
    "by_segment",
    is_flag=True,
    help="Show the VAT each customer segment carries, and its missing VAT numbers.",
)
@click.pass_obj
def report_vat(
    runtime: Runtime,
    start_on: str,
    end_on: str,
    by_customer: bool,
    by_segment: bool,
    customer_code: str | None,
) -> None:
    """Output VAT per month from the invoices actually issued."""
    payload = reporting.vat_return(
        runtime.open(), start_on=start_on, end_on=end_on, customer_code=customer_code
    )
    if by_segment:
        text = table(payload["segments"], ["segment", "invoices", "vat", "without_vat_number"])
    elif by_customer:
        text = table(payload["customers"], ["customer", "vat_number", "invoices", "net", "vat"])
    else:
        text = table(payload["months"], ["month", "invoices", "net", "vat", "credited"])
    text += f"\ntotal_vat\t{payload['total_vat']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("interest")
@click.option(
    "--rate",
    "rate",
    default=None,
    help="Annual rate as a percentage; omit to use each customer's contracted rate.",
)
@click.option("--as-of", "as_of", default=None, help="Day the interest is counted to.")
@customer_option
@click.option(
    "--by-customer", "by_customer", is_flag=True, help="Show the per-customer table only."
)
@click.pass_obj
def report_interest(
    runtime: Runtime,
    rate: str | None,
    as_of: str | None,
    customer_code: str | None,
    by_customer: bool,
) -> None:
    """Interest accrued on overdue invoices by a given day."""
    payload = interest.late_interest(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        annual_rate_bp=None if rate is None else parse_basis_points(rate, field="rate"),
        customer_code=customer_code,
    )
    if by_customer:
        text = table(payload["customers"], ["customer", "accrued", "billed", "unbilled"])
    else:
        text = table(
            payload["invoices"],
            [
                "number",
                "customer",
                "due_on",
                "grace_days",
                "days_late",
                "rate",
                "balance",
                "interest",
            ],
        )
        text += "\n" + table(payload["customers"], ["customer", "accrued", "billed", "unbilled"])
    text += f"\nrate\t{payload['rate']}\ntotal_interest\t{payload['total_interest']}"
    text += f"\nunbilled_interest\t{payload['unbilled_interest']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


COMMANDS = (report_vat, report_interest)
