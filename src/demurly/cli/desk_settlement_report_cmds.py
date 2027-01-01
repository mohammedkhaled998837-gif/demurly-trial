"""The desk settlement reports: the drawer, the paper and how the money arrives."""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import as_of_option, customer_option
from demurly.cli.render import emit, filters, table
from demurly.domain import reporting
from demurly.domain.money import format_cents


@click.command("cheque-redeposits")
@click.option("--by-month", "by_month", is_flag=True, help="Read the paper month by month.")
@click.option(
    "--min-redeposits",
    "min_redeposits",
    default=1,
    show_default=True,
    help="Only paper presented again this often.",
)
@click.pass_obj
def report_cheque_redeposits(runtime: Runtime, min_redeposits: int, by_month: bool) -> None:
    """Cheques the bank refused and the desk put back in."""
    from demurly.domain.cheque_redeposits import cheque_redeposits

    payload = cheque_redeposits(runtime.open(), min_redeposits=min_redeposits)
    text = table(
        payload["cheques"],
        [
            "cheque",
            "reference",
            "bank",
            "customer",
            "amount",
            "redeposits",
            "last_due_on",
            "status",
        ],
    )
    if by_month:
        text += "\n" + table(payload["by_month"], ["month", "cheques", "amount"])
    else:
        text += "\n" + table(payload["by_customer"], ["customer", "cheques", "redeposits", "held"])
    text += f"\ncheques\t{payload['count']}\tpresented again {payload['redeposits']}"
    text += f"\nheld after a return\t{payload['held']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("cheque-returns")
@click.option("--by-month", "by_month", is_flag=True, help="Read the returns month by month.")
@click.pass_obj
def report_cheque_returns(runtime: Runtime, by_month: bool) -> None:
    """Returned cheques by the reason the bank gave."""
    from demurly.domain.cheque_return_reasons import cheque_return_reasons

    payload = cheque_return_reasons(runtime.open())
    text = table(payload["reasons"], ["reason", "cheques", "customers", "amount"])
    if by_month:
        text += "\n" + table(payload["by_month"], ["month", "cheques", "amount"])
    else:
        text += "\n" + table(payload["by_bank"], ["bank", "cheques", "amount"])
    text += f"\nreturned\t{payload['count']}\tamount {payload['amount']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("drawer")
@as_of_option
@customer_option
@click.option("--by-bank", "by_bank", is_flag=True, help="Group the paper by the bank on it.")
@click.option(
    "--by-month", "by_month", is_flag=True, help="Group the paper by the month it falls due."
)
@click.pass_obj
def report_drawer(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    by_bank: bool,
    by_month: bool,
) -> None:
    """The drawer as one position: how much paper, whose, and how concentrated."""
    from demurly.domain.drawer import drawer
    from demurly.domain.reporting import today

    payload = drawer(
        runtime.open(), as_of=as_of or today().isoformat(), customer_code=customer_code
    )
    text = table(
        payload["cheques"], ["customer", "reference", "bank", "due_on", "due_in_days", "amount"]
    )
    if by_month:
        text += "\n" + table(payload["by_month"], ["month", "cheques", "amount"])
    elif by_bank:
        text += "\n" + table(payload["by_bank"], ["bank", "cheques", "amount", "share"])
    else:
        text += "\n" + table(payload["by_customer"], ["customer", "cheques", "amount", "share"])
    text += f"\ntotal\t{payload['total']}\tthis week {payload['due_this_week']}"
    text += f"\noverdue\t{format_cents(payload['overdue_cents'])}"
    text += f"\ntop three\t{payload['top_three_share']}%"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("roll-forward")
@as_of_option
@customer_option
@click.option("--months", "months", default=6, show_default=True, help="How many months back.")
@click.pass_obj
def report_roll_forward(
    runtime: Runtime, as_of: str | None, customer_code: str | None, months: int
) -> None:
    """The receivables bridge between two month ends."""
    from demurly.domain.reporting import today
    from demurly.domain.roll_forward import roll_forward

    payload = roll_forward(
        runtime.open(),
        as_of=as_of or today().isoformat(),
        months=months,
        customer_code=customer_code,
    )
    text = table(
        payload["months"], ["month", "opening", "billed", "collected", "given_up", "closing"]
    )
    text += f"\nopening\t{payload['opening']}\tclosing {payload['closing']}"
    text += f"\nledger\t{payload['actual']}\tdifference {payload['difference']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("statements")
@as_of_option
@customer_option
@click.option("--from", "start_on", default=None, help="First issue date of a window.")
@click.option("--to", "end_on", default=None, help="Last issue date of a window.")
@click.option("--all", "every_account", is_flag=True, help="Include accounts with nothing to say.")
@click.pass_obj
def report_statements(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    start_on: str | None,
    end_on: str | None,
    every_account: bool,
) -> None:
    """The month-end statements, for every account that has something to say."""
    from demurly.domain.bulk_statements import bulk_statements
    from demurly.domain.reporting import today

    payload = bulk_statements(
        runtime.open(),
        as_of=as_of or end_on or today().isoformat(),
        start_on=start_on,
        end_on=end_on,
        only_owing=not every_account,
        customer_code=customer_code,
    )
    text = table(
        payload["statements"], ["customer", "name", "invoices", "outstanding", "disputed", "email"]
    )
    text += f"\nstatements\t{payload['count']}\toutstanding {payload['outstanding']}"
    text += f"\ndisputed\t{format_cents(payload['disputed_cents'])}"
    text += f"\nno email\t{payload['missing_email']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("payment-methods")
@as_of_option
@customer_option
@click.option("--months", "months", default=6, show_default=True, help="How many months back.")
@click.option("--by-customer", "by_customer", is_flag=True, help="Read the mix per account.")
@click.option("--by-segment", "by_segment", is_flag=True, help="Read the mix per trade.")
@click.pass_obj
def report_payment_methods(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    months: int,
    by_customer: bool,
    by_segment: bool,
) -> None:
    """How the money arrives: cash, transfer, card or paper, month by month."""
    from demurly.domain.payment_methods import payment_methods
    from demurly.domain.reporting import today

    payload = payment_methods(
        runtime.open(),
        as_of=as_of or today().isoformat(),
        months=months,
        customer_code=customer_code,
    )
    if by_segment:
        text = table(payload["by_segment"], ["segment", "customers", "receipts", "amount"])
    elif by_customer:
        text = table(payload["by_customer"], ["customer", "receipts", "amount", "main_method"])
    else:
        columns = ["month", "total"]
        for method in payload["by_method"]:
            columns.append(str(method["method"]))
        text = table(payload["months"], columns)
        text += "\n" + table(
            payload["by_method"], ["method", "receipts", "customers", "amount", "share"]
        )
    text += f"\ntotal\t{payload['total']}\treceipts {payload['receipts']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("credit-balance-mix")
@click.pass_obj
def report_credit_balance_mix(runtime: Runtime) -> None:
    """Money the customers have left with the desk."""
    from demurly.domain.credit_balance_mix import credit_balance_mix

    payload = credit_balance_mix(runtime.open())
    text = table(payload["accounts"], ["customer", "balance"])
    text += f"\naccounts\t{payload['count']}\tbalance {payload['balance']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("shared-payments")
@click.pass_obj
def report_shared_payments(runtime: Runtime) -> None:
    """The receipts that settled more than one bill."""
    from demurly.domain.shared_payments import shared_payments

    payload = shared_payments(runtime.open())
    text = table(
        payload["payments"],
        ["reference", "customer", "received_on", "invoices", "amount", "allocated"],
    )
    text += f"\npayments\t{payload['count']}\tinvoices {payload['invoices']}"
    text += f"\tunallocated {format_cents(payload['unallocated_cents'])}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("cheque-status-mix")
@click.option("--months", "months", default=6, show_default=True, help="How many months back.")
@click.pass_obj
def report_cheque_status_mix(runtime: Runtime, months: int) -> None:
    """What became of the paper, month by month."""
    from demurly.domain.cheque_status_mix import cheque_status_mix

    payload = cheque_status_mix(runtime.open(), months=max(months, 1))
    text = table(payload["rows"], ["month", "status", "cheques", "amount"])
    text += f"\ncheques\t{payload['cheques']}\tamount {payload['amount']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("payment-size-mix")
@click.pass_obj
def report_payment_size_mix(runtime: Runtime) -> None:
    """The money that arrives, read by the size of each receipt."""
    from demurly.domain.payment_size_mix import payment_size_mix

    payload = payment_size_mix(runtime.open())
    text = table(payload["bands"], ["band", "receipts", "amount", "share", "average"])
    text += f"\nreceipts\t{payload['receipts']}\tamount {payload['amount']}"
    text += f"\taverage {payload['average']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("cheque-customer-mix")
@click.pass_obj
def report_cheque_customer_mix(runtime: Runtime) -> None:
    """How much of each account's money arrives on paper."""
    from demurly.domain.cheque_customer_mix import cheque_customer_mix

    payload = cheque_customer_mix(runtime.open())
    text = table(
        payload["accounts"],
        ["customer", "cheques", "cheque_money", "receipts", "receipt_money", "paper_share"],
    )
    text += f"\naccounts\t{payload['count']}\tpaper {payload['paper_share']}%"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("cheque-lag")
@click.pass_obj
def report_cheque_lag(runtime: Runtime) -> None:
    """How far ahead of its due day each cheque was written."""
    from demurly.domain.cheque_lag import cheque_lag

    payload = cheque_lag(runtime.open())
    text = table(payload["bands"], ["band", "cheques", "amount", "share"])
    text += f"\ncheques\t{payload['cheques']}\tamount {payload['amount']}"
    text += f"\tlongest {payload['longest_lag_days']} days\taverage {payload['average_lag_days']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("cheque-bank-mix")
@click.pass_obj
def report_cheque_bank_mix(runtime: Runtime) -> None:
    """Which banks the paper comes from, and which of it bounces."""
    from demurly.domain.cheque_bank_mix import cheque_bank_mix

    payload = cheque_bank_mix(runtime.open())
    text = table(
        payload["banks"],
        ["bank", "cheques", "held", "cleared", "bounced", "cancelled", "bounce_share", "amount"],
    )
    text += f"\nbanks\t{payload['count']}\tcheques {payload['cheques']}\tamount {payload['amount']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("cheque-flow")
@click.option("--since", "since", default=None, help="First month of receipt to report on.")
@click.option(
    "--by-bank", "by_bank", is_flag=True, help="Group the drawer by the bank on the paper."
)
@click.option("--by-customer", "by_customer", is_flag=True, help="Group the drawer by account.")
@customer_option
@click.pass_obj
def report_cheque_flow(
    runtime: Runtime,
    since: str | None,
    by_bank: bool,
    by_customer: bool,
    customer_code: str | None,
) -> None:
    """The drawer month by month: paper in, money out, paper back."""
    from demurly.domain.cheque_flow import cheque_flow

    payload = cheque_flow(runtime.open(), since=since, customer_code=customer_code)
    if by_customer:
        text = table(
            payload["by_customer"], ["customer", "cheques", "received", "bounced", "bounce_rate"]
        )
    elif by_bank:
        text = table(
            payload["by_bank"],
            ["bank", "cheques", "received", "cleared", "bounced", "held", "bounce_rate"],
        )
    else:
        text = table(
            payload["months"],
            ["month", "cheques", "received", "cleared_amount", "bounced_amount", "bounce_rate"],
        )
    text += f"\ntotal\t{payload['cheques']}\t{payload['received']}\tbounced {payload['bounced']}"
    text += f"\nshare\t{payload['bounce_rate']}% came back"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("cheque-unpresented")
@as_of_option
@click.option(
    "--grace-days", "grace_days", default=0, show_default=True, help="Days past the date to allow."
)
@click.pass_obj
def report_cheque_unpresented(runtime: Runtime, as_of: str | None, grace_days: int) -> None:
    """Cheques that fell due and nobody took to the bank."""
    from demurly.domain.unpresented_cheques import unpresented_cheques

    payload = unpresented_cheques(
        runtime.open(), as_of=as_of or reporting.today().isoformat(), grace_days=grace_days
    )
    text = table(
        payload["cheques"],
        ["reference", "bank", "customer", "received_on", "due_on", "days_past", "amount"],
    )
    text += "\n" + table(payload["by_bank"], ["bank", "cheques", "amount"])
    text += f"\nunpresented\t{payload['count']}\tamount {payload['amount']}"
    text += f"\noldest\t{payload['oldest_days']} days past"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("cheque-clearing")
@click.pass_obj
def report_cheque_clearing(runtime: Runtime) -> None:
    """Cleared cheques by the days between the day due and the day paid."""
    from demurly.domain.cheque_clearing import cheque_clearing

    payload = cheque_clearing(runtime.open())
    text = table(payload["by_bank"], ["bank", "cheques", "average_days", "amount"])
    text += "\n" + table(
        payload["cheques"],
        ["reference", "bank", "customer", "due_on", "cleared_on", "days", "amount"],
    )
    text += f"\ncleared\t{payload['count']}\tamount {payload['amount']}"
    text += f"\naverage days\t{payload['average_days']}"
    emit(payload, as_json=runtime.as_json, text=text)


COMMANDS: tuple[click.Command, ...] = (
    report_credit_balance_mix,
    report_shared_payments,
    report_cheque_status_mix,
    report_payment_size_mix,
    report_cheque_customer_mix,
    report_cheque_lag,
    report_cheque_bank_mix,
    report_cheque_unpresented,
    report_cheque_redeposits,
    report_cheque_returns,
    report_drawer,
    report_roll_forward,
    report_statements,
    report_payment_methods,
    report_cheque_flow,
    report_cheque_clearing,
)
