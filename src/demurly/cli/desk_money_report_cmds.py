"""The desk money reports: unbilled work, revenue, disputes and collection.

The settlement reports for the drawer and the paper live in
`desk_settlement_report_cmds.py`; both are attached to the report group at import time.
"""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import as_of_option, customer_option
from demurly.cli.render import emit, filters, table
from demurly.domain import receivables, reporting
from demurly.domain.money import parse_cents


@click.command("unbilled")
@customer_option
@click.option(
    "--min-amount", "min_amount", default="0.00", show_default=True, help="Only bigger ones."
)
@click.option(
    "--by-segment", "by_segment", is_flag=True, help="Roll the unbilled money up by segment."
)
@click.option("--by-kind", "by_kind", is_flag=True, help="Split the unbilled money by charge kind.")
@click.pass_obj
def report_unbilled(
    runtime: Runtime,
    customer_code: str | None,
    min_amount: str,
    by_segment: bool,
    by_kind: bool,
) -> None:
    """Periods waiting for an invoice, per customer."""
    payload = receivables.unbilled(
        runtime.open(),
        customer_code=customer_code,
        min_amount_cents=parse_cents(min_amount, field="min_amount"),
    )
    if by_kind:
        text = table(payload["by_kind"], ["kind", "periods", "unbilled", "invoiced"])
    elif by_segment:
        text = table(payload["by_segment"], ["segment", "billed", "unbilled"])
    else:
        text = table(
            payload["customers"], ["customer_code", "periods", "invoiced", "unbilled", "waived"]
        )
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("revenue")
@customer_option
@click.option("--from", "start_on", default=None, help="First issue date of a window.")
@click.option("--to", "end_on", default=None, help="Last issue date of a window.")
@click.option("--by-kind", "by_kind", is_flag=True, help="Split the money by charge kind.")
@click.option("--by-carrier", "by_carrier", is_flag=True, help="Split the money by carrier.")
@click.option(
    "--by-segment", "by_segment", is_flag=True, help="Roll the invoiced money up by segment."
)
@click.pass_obj
def report_revenue(
    runtime: Runtime,
    customer_code: str | None,
    start_on: str | None,
    end_on: str | None,
    by_kind: bool,
    by_segment: bool,
    by_carrier: bool,
) -> None:
    """Issued invoice totals per month."""
    payload = reporting.revenue(
        runtime.open(),
        customer_code=customer_code,
        start_on=start_on,
        end_on=end_on,
        by_kind=by_kind,
    )
    if by_carrier:
        text = table(
            reporting.revenue_by_carrier(runtime.open(), start_on=start_on, end_on=end_on),
            ["carrier", "invoices", "amount", "share"],
        )
        emit(payload, as_json=runtime.as_json, text=text)
        return
    text = table(payload["months"], ["month", "invoices", "subtotal", "discount", "total"])
    if by_segment:
        text += "\n" + table(payload["by_segment"], ["segment", "invoices", "total"])
    else:
        text += "\n" + table(payload["customers"], ["customer", "invoices", "amount"])
    if by_kind:
        text += "\n" + table(payload["kinds"], ["charge_kind", "invoices", "amount"])
    text += filters(payload, "customer", "window")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("disputes")
@as_of_option
@customer_option
@click.option(
    "--due-within", "due_within", default=None, type=int, help="Also list decisions due in N days."
)
@click.pass_obj
def report_disputes(
    runtime: Runtime, as_of: str | None, customer_code: str | None, due_within: int | None
) -> None:
    """Dispute counts, waived money, and how long the open ones have waited."""
    payload = reporting.disputes(
        runtime.open(), as_of=as_of, customer_code=customer_code, due_within=due_within
    )
    text = table(payload["statuses"], ["status", "disputes", "waived"])
    text += "\n" + table(
        payload["open"],
        ["id", "container", "customer", "charge_kind", "opened_on", "opened_by", "days_open"],
    )
    if payload["past_deadline"]:
        text += "\n" + table(
            payload["past_deadline"], ["id", "container", "respond_by", "days_left"]
        )
    if payload["due_soon"]:
        text += "\n" + table(payload["due_soon"], ["id", "container", "respond_by", "days_left"])
    text += "\n" + table(payload["ageing"], ["band", "disputes"])
    text += f"\noldest_open_days\t{payload['oldest_open_days']}"
    text += f"\npast_deadline\t{len(payload['past_deadline'])}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("provision")
@as_of_option
@customer_option
@click.option("--rates", "rates", default=None, help="Four percentages, one per ageing bucket.")
@click.option(
    "--min-amount", "min_amount", default="0.00", show_default=True, help="Only bigger ones."
)
@click.option("--by-segment", "by_segment", is_flag=True, help="Read the allowance per trade.")
@click.pass_obj
def report_provision(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    rates: str | None,
    min_amount: str,
    by_segment: bool,
) -> None:
    """The allowance for doubtful debts the ageing supports."""
    from demurly.domain.provision import parse_rates, provision

    payload = provision(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        customer_code=customer_code,
        rates=None if rates is None else parse_rates(rates),
        min_amount_cents=parse_cents(min_amount, field="min_amount"),
    )
    text = table(payload["buckets"], ["bucket", "invoices", "balance", "rate_pct", "provision"])
    if by_segment:
        text += "\n" + table(
            payload["by_segment"], ["segment", "customers", "balance", "provision"]
        )
    else:
        text += "\n" + table(payload["customers"], ["customer", "balance", "provision"])
    text += f"\nbalance\t{payload['balance']}\nprovision\t{payload['provision']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("dispute-age-by-reason")
@as_of_option
@click.pass_obj
def report_dispute_age_by_reason(runtime: Runtime, as_of: str | None) -> None:
    """How long each kind of argument stays open."""
    from demurly.domain.dispute_age_by_reason import dispute_age_by_reason

    day = as_of or reporting.today().isoformat()
    payload = dispute_age_by_reason(runtime.open(), as_of=day)
    text = table(
        payload["reasons"],
        ["reason", "disputes", "average_days", "oldest_days", "first_opened"],
    )
    text += f"\nas of\t{payload['as_of']}\tdisputes {payload['disputes']}"
    text += f"\taverage {payload['average_days']} days"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("dispute-ageing")
@as_of_option
@customer_option
@click.option(
    "--by-month", "by_month", is_flag=True, help="Read the open disputes by month opened."
)
@click.pass_obj
def report_dispute_ageing(
    runtime: Runtime, as_of: str | None, customer_code: str | None, by_month: bool
) -> None:
    """The open disputes by how long they have stood."""
    from demurly.domain.dispute_ageing import open_dispute_ageing

    payload = open_dispute_ageing(runtime.open(), as_of=as_of or reporting.today().isoformat())
    if customer_code:
        wanted = customer_code.strip().upper()
        payload["disputes"] = [
            entry for entry in payload["disputes"] if str(entry["customer"]).upper() == wanted
        ]
        payload["by_customer"] = [
            entry for entry in payload["by_customer"] if str(entry["customer"]).upper() == wanted
        ]
    text = table(
        payload["disputes"],
        ["dispute", "customer", "container", "opened_on", "days_open", "amount"],
    )
    text += "\n" + table(payload["bands"], ["band", "disputes", "amount"])
    if by_month:
        text += "\n" + table(payload["by_month"], ["month", "disputes", "oldest_days", "amount"])
    else:
        text += "\n" + table(
            payload["by_customer"], ["customer", "disputes", "oldest_days", "amount"]
        )
    text += f"\nopen\t{payload['count']}\tamount {payload['amount']}"
    text += f"\noldest\t{payload['oldest_days']} days"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("unbilled-age")
@as_of_option
@customer_option
@click.option(
    "--min-amount", "min_amount", default="0.00", show_default=True, help="Only bigger ones."
)
@click.option("--by-carrier", "by_carrier", is_flag=True, help="Read the wait per carrier.")
@click.pass_obj
def report_unbilled_age(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    min_amount: str,
    by_carrier: bool,
) -> None:
    """The closed clocks still waiting for an invoice, by how long they waited."""
    from demurly.domain.unbilled_age import unbilled_age

    payload = unbilled_age(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        min_amount_cents=parse_cents(min_amount, field="min_amount"),
    )
    if customer_code:
        wanted = customer_code.strip().upper()
        payload["periods"] = [
            entry for entry in payload["periods"] if str(entry["customer"]).upper() == wanted
        ]
        payload["by_customer"] = [
            entry for entry in payload["by_customer"] if str(entry["customer"]).upper() == wanted
        ]
    text = table(
        payload["periods"],
        ["period", "customer", "container", "kind", "end_on", "days_waiting", "amount"],
    )
    text += "\n" + table(payload["bands"], ["band", "periods", "amount"])
    if by_carrier:
        text += "\n" + table(payload["by_carrier"], ["carrier", "periods", "oldest_days", "amount"])
    else:
        text += "\n" + table(
            payload["by_customer"], ["customer", "periods", "oldest_days", "amount"]
        )
    text += f"\nperiods\t{payload['count']}\tamount {payload['amount']}"
    text += f"\noldest\t{payload['oldest_days']} days"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("free-day-by-customer")
@click.pass_obj
def report_free_day_by_customer(runtime: Runtime) -> None:
    """Who is getting the free time, and how far off the book they are."""
    from demurly.domain.free_day_by_customer import free_day_by_customer

    payload = free_day_by_customer(runtime.open())
    text = table(
        payload["accounts"],
        ["customer", "periods", "free_days", "billable_days", "free_share", "times_median"],
    )
    text += f"\naccounts\t{payload['count']}\tmedian {payload['median_free_days']}"
    text += f"\tover the median {payload['over_median']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("dispute-decision-lag")
@click.pass_obj
def report_dispute_decision_lag(runtime: Runtime) -> None:
    """How long each decider takes to close an argument."""
    from demurly.domain.dispute_decision_lag import dispute_decision_lag

    payload = dispute_decision_lag(runtime.open())
    text = table(
        payload["deciders"],
        ["decider", "decided", "average_days", "longest_days"],
    )
    text += f"\ndecided\t{payload['decided']}\topen {payload['open_disputes']}"
    text += f"\toldest open {payload['oldest_open_days']} days"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("revenue-concentration")
@click.option("--top", "top", default=5, show_default=True, help="How many accounts to list.")
@click.pass_obj
def report_revenue_concentration(runtime: Runtime, top: int) -> None:
    """How much of the book a handful of accounts carries."""
    from demurly.domain.revenue_concentration import revenue_concentration

    payload = revenue_concentration(runtime.open(), top=max(top, 1))
    text = table(
        payload["accounts"],
        ["customer", "invoices", "amount", "share", "running_share"],
    )
    text += f"\naccounts\t{payload['count']}\tamount {payload['amount']}"
    text += f"\tfour fifths from {payload['accounts_for_four_fifths']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("collection-lag")
@click.pass_obj
def report_collection_lag(runtime: Runtime) -> None:
    """How long after the due day the money actually arrives."""
    from demurly.domain.collection_lag import collection_lag

    payload = collection_lag(runtime.open())
    text = table(
        payload["accounts"],
        ["customer", "invoices", "average_days", "worst_days"],
    )
    text += f"\naccounts\t{payload['count']}\taverage {payload['average_days']} days"
    text += f"\tlate {payload['late_accounts']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("dispute-reason-mix")
@click.pass_obj
def report_dispute_reason_mix(runtime: Runtime) -> None:
    """What customers argue about, and what each argument costs."""
    from demurly.domain.dispute_reason_mix import dispute_reason_mix

    payload = dispute_reason_mix(runtime.open())
    text = table(
        payload["reasons"],
        ["reason", "disputes", "share", "argued", "waived", "waived_share"],
    )
    text += f"\ndisputes\t{payload['disputes']}\targued {payload['argued']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("dispute-recovery")
@click.pass_obj
def report_dispute_recovery(runtime: Runtime) -> None:
    """Disputed money by how the argument ended, with what was given up."""
    from demurly.domain.dispute_recovery import dispute_recovery

    payload = dispute_recovery(runtime.open())
    text = table(
        payload["statuses"],
        ["status", "disputes", "argued", "waived", "held", "waived_share"],
    )
    text += (
        f"\ndisputes\t{payload['disputes']}\targued {payload['argued']}"
        f"\theld {payload['held']}\twaived {payload['waived_share']}%"
    )
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("customer-scorecard")
@click.pass_obj
def report_customer_scorecard(runtime: Runtime) -> None:
    """Every account with what it was billed, what is due and what it promised."""
    from demurly.domain.customer_scorecard import customer_scorecard

    payload = customer_scorecard(runtime.open())
    text = table(
        payload["accounts"],
        [
            "customer",
            "invoices",
            "billed",
            "open",
            "settled",
            "promises",
            "kept_share",
            "over_limit",
        ],
    )
    text += f"\naccounts\t{payload['count']}\tbilled {payload['billed']}\topen {payload['open']}"
    emit(payload, as_json=runtime.as_json, text=text)


COMMANDS: tuple[click.Command, ...] = (
    report_dispute_age_by_reason,
    report_unbilled,
    report_revenue,
    report_disputes,
    report_provision,
    report_dispute_ageing,
    report_unbilled_age,
    report_free_day_by_customer,
    report_dispute_decision_lag,
    report_revenue_concentration,
    report_collection_lag,
    report_dispute_reason_mix,
    report_dispute_recovery,
    report_customer_scorecard,
)
