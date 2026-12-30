"""The adjustment reports: credit notes, write-offs, waivers and discounts.

Attached to the report group at import time, beside the money, collection and
worklist reports."""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.render import emit, table


@click.command("adjustment-lag")
@click.pass_obj
def report_adjustment_lag(runtime: Runtime) -> None:
    """How late a mistake is corrected, measured from the bill it was on."""
    from demurly.domain.adjustment_lag import adjustment_lag

    payload = adjustment_lag(runtime.open())
    text = table(payload["notes"], ["invoice", "customer", "lag_days", "amount", "reason"])
    text += f"\nnotes\t{payload['count']}\taverage {payload['average_days']} days"
    text += f"\tsame day {payload['same_day']}\twithin a week {payload['within_a_week']}"
    text += f"\tlater {payload['later']}\tamount {payload['amount']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("credit-note-reasons")
@click.option("--by-month", "by_month", is_flag=True, help="Read the notes month by month.")
@click.pass_obj
def report_credit_note_reasons(runtime: Runtime, by_month: bool) -> None:
    """The credit notes by the reason written on them."""
    from demurly.domain.credit_note_reasons import credit_note_reasons

    payload = credit_note_reasons(runtime.open())
    text = table(payload["reasons"], ["reason", "notes", "customers", "amount"])
    if by_month:
        text += "\n" + table(payload["by_month"], ["month", "notes", "amount"])
    else:
        text += "\n" + table(payload["by_actor"], ["issued_by", "notes", "amount"])
    text += f"\nnotes\t{payload['count']}\tamount {payload['amount']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("write-off-ageing")
@click.option("--by-month", "by_month", is_flag=True, help="Read the write-offs month by month.")
@click.pass_obj
def report_write_off_ageing(runtime: Runtime, by_month: bool) -> None:
    """The money given up, by the age of the bill on the day it was given up."""
    from demurly.domain.write_off_ageing import write_off_ageing

    payload = write_off_ageing(runtime.open())
    text = table(payload["bands"], ["band", "write_offs", "amount"])
    if by_month:
        text += "\n" + table(payload["by_month"], ["month", "write_offs", "average_days", "amount"])
    else:
        text += "\n" + table(
            payload["write_offs"],
            ["invoice", "customer", "issued_on", "written_on", "days_old", "amount"],
        )
    text += f"\nwrite-offs\t{payload['count']}\tamount {payload['amount']}"
    text += f"\naverage age\t{payload['average_days']} days\tearly {payload['early_share']}%"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("write-off-vs-credit")
@click.option("--months", "months", default=6, show_default=True, help="How many months back.")
@click.pass_obj
def report_write_off_vs_credit(runtime: Runtime, months: int) -> None:
    """Two ways to take money off a bill, side by side."""
    from demurly.domain.write_off_vs_credit import write_off_vs_credit

    payload = write_off_vs_credit(runtime.open(), months=max(months, 1))
    text = table(
        payload["months"],
        ["month", "credit_notes", "credited", "write_offs", "written_off", "written_share"],
    )
    text += f"\ncredited {payload['credited']}\twritten off {payload['written_off']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("partial-payers")
@click.pass_obj
def report_partial_payers(runtime: Runtime) -> None:
    """The bills that came in more than one payment."""
    from demurly.domain.partial_payers import partial_payers

    payload = partial_payers(runtime.open())
    text = table(
        payload["invoices"],
        ["invoice", "customer", "pieces", "total", "paid", "short"],
    )
    text += f"\ninvoices\t{payload['count']}\tpieces {payload['pieces']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("waiver-by-customer")
@click.pass_obj
def report_waiver_by_customer(runtime: Runtime) -> None:
    """Which accounts the goodwill goes to."""
    from demurly.domain.waiver_by_customer import waiver_by_customer

    payload = waiver_by_customer(runtime.open())
    text = table(
        payload["accounts"],
        ["customer", "waivers", "periods", "amount", "average", "share"],
    )
    text += f"\naccounts\t{payload['count']}\twaivers {payload['waivers']}"
    text += f"\tamount {payload['amount']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("credit-note-size-mix")
@click.pass_obj
def report_credit_note_size_mix(runtime: Runtime) -> None:
    """How big the corrections are."""
    from demurly.domain.credit_note_size_mix import credit_note_size_mix

    payload = credit_note_size_mix(runtime.open())
    text = table(payload["bands"], ["band", "notes", "amount", "share"])
    text += f"\nnotes\t{payload['notes']}\tamount {payload['amount']}"
    text += f"\taverage {payload['average']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("invoice-vat-mix")
@click.option("--months", "months", default=6, show_default=True, help="How many months back.")
@click.pass_obj
def report_invoice_vat_mix(runtime: Runtime, months: int) -> None:
    """How much of each month's billing is tax the desk only passes on."""
    from demurly.domain.invoice_vat_mix import invoice_vat_mix

    payload = invoice_vat_mix(runtime.open(), months=max(months, 1))
    text = table(payload["months"], ["month", "invoices", "net", "tax", "total", "tax_share"])
    text += f"\nnet {payload['net']}\ttax {payload['tax']}\tshare {payload['tax_share']}%"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("invoice-discount-mix")
@click.pass_obj
def report_invoice_discount_mix(runtime: Runtime) -> None:
    """Who gets a discount, and how much of the bill it takes."""
    from demurly.domain.invoice_discount_mix import invoice_discount_mix

    payload = invoice_discount_mix(runtime.open())
    text = table(
        payload["accounts"],
        ["customer", "invoices", "discount", "subtotal", "discount_share"],
    )
    text += f"\naccounts\t{payload['count']}\twith a discount {payload['with_discount']}"
    text += f"\tdiscount {payload['discount']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("write-off-reasons")
@click.pass_obj
def report_write_off_reasons(runtime: Runtime) -> None:
    """The reasons balances were given up, and what each one cost."""
    from demurly.domain.write_off_reasons import write_off_reasons

    payload = write_off_reasons(runtime.open())
    text = table(
        payload["reasons"],
        ["reason", "write_offs", "invoices", "amount", "average", "share"],
    )
    text += f"\nwrite-offs\t{payload['write_offs']}\tamount {payload['amount']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("waiver-reasons")
@click.pass_obj
def report_waiver_reasons(runtime: Runtime) -> None:
    """The reasons the desk gave money away, and what each one cost."""
    from demurly.domain.waiver_reasons import waiver_reasons

    payload = waiver_reasons(runtime.open())
    text = table(
        payload["reasons"],
        ["reason", "waivers", "periods", "amount", "average", "share"],
    )
    text += f"\nwaivers\t{payload['waivers']}\tamount {payload['amount']}"
    emit(payload, as_json=runtime.as_json, text=text)


COMMANDS: tuple[click.Command, ...] = (
    report_waiver_by_customer,
    report_credit_note_size_mix,
    report_invoice_vat_mix,
    report_adjustment_lag,
    report_credit_note_reasons,
    report_write_off_ageing,
    report_write_off_vs_credit,
    report_partial_payers,
    report_invoice_discount_mix,
    report_write_off_reasons,
    report_waiver_reasons,
)
