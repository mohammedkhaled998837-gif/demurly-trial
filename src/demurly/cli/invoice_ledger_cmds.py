"""Reading and closing an invoice: its view, the ledger, interest and voids.

Building an invoice is one job; what a desk does with it afterwards is another,
so the two live apart and the invoice group attaches both.
"""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.render import emit, table
from demurly.domain.interest_billing import charge_interest, preview_interest
from demurly.domain.invoices import invoice_view, void_invoice
from demurly.domain.money import format_cents, parse_basis_points, parse_cents
from demurly.domain.reporting import today
from demurly.specs.enums import InvoiceStatus
from demurly.store import billing


@click.command("show")
@click.option("--number", required=True)
@click.pass_obj
def invoice_show(runtime: Runtime, number: str) -> None:
    """Show one invoice with its lines and balance."""
    view = invoice_view(runtime.open(), number)
    lines = view["lines"]
    for line in lines:
        line["amount"] = format_cents(int(line["amount_cents"]))
    invoice = view["invoice"]
    text = table(lines, ["description", "quantity_days", "unit_cents", "amount"]) + (
        f"\nkind\t{invoice['kind']}"
        f"\nnet\t{format_cents(int(invoice['subtotal_cents']) - int(invoice['discount_cents']))}"
        f"\nvat\t{format_cents(int(invoice['vat_cents']))}"
        f"\ntotal\t{format_cents(int(invoice['total_cents']))}"
        f"\npaid\t{format_cents(view['paid_cents'])}"
        f"\noutstanding\t{format_cents(view['outstanding_cents'])}"
    )
    emit(view, as_json=runtime.as_json, text=text)


@click.command("list")
@click.option("--status", default=None, type=click.Choice([item.value for item in InvoiceStatus]))
@click.option("--customer", "customer_code", default=None)
@click.option(
    "--kind",
    default=None,
    type=click.Choice(["charges", "interest"]),
    help="Charges on periods, or billed interest.",
)
@click.option(
    "--min-amount", "min_amount", default="0.00", show_default=True, help="Only bigger ones."
)
@click.pass_obj
def invoice_list(
    runtime: Runtime,
    status: str | None,
    customer_code: str | None,
    kind: str | None,
    min_amount: str,
) -> None:
    """List invoices."""
    rows = billing.list_invoices(
        runtime.open().connection,
        status=None if status is None else InvoiceStatus.parse(status, field="status"),
        customer_code=customer_code,
        kind=kind,
    )
    floor = parse_cents(min_amount, field="min_amount")
    rows = [row for row in rows if int(row["total_cents"]) >= floor]
    for row in rows:
        row["total"] = format_cents(int(row["total_cents"]))
        row["vat"] = format_cents(int(row["vat_cents"]))
    emit(
        rows,
        as_json=runtime.as_json,
        text=table(
            rows,
            ["number", "customer_code", "kind", "issued_on", "due_on", "vat", "total", "status"],
        ),
    )


@click.command("interest")
@click.option(
    "--rate",
    "rate",
    default=None,
    help="Annual rate as a percentage; omit to use each customer's agreed rate.",
)
@click.option("--as-of", "as_of", default=None, help="Day the interest is counted to.")
@click.option("--customer", "customer_code", default=None, help="Bill one customer only.")
@click.option(
    "--preview",
    is_flag=True,
    help="Show what a run would charge today, without raising an invoice.",
)
@click.option("--actor", required=True)
@click.pass_obj
def invoice_interest(
    runtime: Runtime,
    rate: str | None,
    as_of: str | None,
    customer_code: str | None,
    preview: bool,
    actor: str,
) -> None:
    """Bill the interest accrued on overdue invoices, or show what a run would bill."""
    rate_bp = None if rate is None else parse_basis_points(rate, field="rate")
    day = as_of or today().isoformat()
    if preview:
        result = preview_interest(
            runtime.open(),
            as_of=day,
            annual_rate_bp=rate_bp,
            customer_code=customer_code,
        )
        columns = ["customer", "invoices", "interest", "vat", "total"]
    else:
        result = charge_interest(
            runtime.open(),
            actor=actor,
            as_of=day,
            annual_rate_bp=rate_bp,
            customer_code=customer_code,
        )
        columns = ["number", "customer", "invoices", "interest", "vat", "total"]
    text = table(result["invoices"], columns)
    text += f"\nrate\t{result['rate']}\ntotal_interest\t{result['total_interest']}"
    for item in result.get("refused", []):
        text += f"\nrefused\t{item['customer']}\t{item['code']}\t{item['detail']}"
    emit(result, as_json=runtime.as_json, text=text)


@click.command("void")
@click.option("--number", required=True)
@click.option("--reason", required=True)
@click.option("--actor", required=True)
@click.pass_obj
def invoice_void(runtime: Runtime, number: str, reason: str, actor: str) -> None:
    """Void an unpaid invoice and return its periods to closed."""
    invoice = void_invoice(runtime.open(), actor=actor, number=number, reason=reason)
    emit(
        invoice,
        as_json=runtime.as_json,
        text=f"{invoice['number']}\t{invoice['status']}",
    )


COMMANDS: tuple[click.Command, ...] = (
    invoice_show,
    invoice_list,
    invoice_interest,
    invoice_void,
)
