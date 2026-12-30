"""The collection reports: what was promised, what was chased and what came in.

Attached to the report group at import time."""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import as_of_option, customer_option
from demurly.cli.render import emit, filters, table
from demurly.domain import receivables, reporting


@click.command("promise-kept-days")
@click.pass_obj
def report_promise_kept_days(runtime: Runtime) -> None:
    """How early or late the promises were kept, against the date promised."""
    from demurly.domain.promise_kept_days import promise_kept_days

    payload = promise_kept_days(runtime.open())
    text = table(payload["bands"], ["band", "promises", "share"])
    text += f"\nkept\t{payload['kept']}\tbroken {payload['broken']}"
    text += f"\taverage {payload['average_days']} days\tlatest {payload['latest_days']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("payment-frequency")
@click.pass_obj
def report_payment_frequency(runtime: Runtime) -> None:
    """How often each account actually sends money."""
    from demurly.domain.payment_frequency import payment_frequency

    payload = payment_frequency(runtime.open())
    text = table(
        payload["accounts"],
        ["customer", "receipts", "months", "per_month", "amount", "average", "last_on"],
    )
    text += f"\naccounts\t{payload['count']}\treceipts {payload['receipts']}"
    text += f"\tamount {payload['amount']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("collections")
@as_of_option
@customer_option
@click.option("--months", default=6, show_default=True, type=int, help="How many months back.")
@click.option(
    "--by-customer",
    "by_customer",
    is_flag=True,
    help="Show the window as one line per customer instead of one line per month.",
)
@click.option("--top", "top", default=None, type=int, help="Only the biggest customers.")
@click.option(
    "--by-segment",
    "by_segment",
    is_flag=True,
    help="Read the window per customer segment instead.",
)
@click.pass_obj
def report_collections(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    months: int,
    by_customer: bool,
    top: int | None,
    by_segment: bool,
) -> None:
    """What was billed, what came in, and what was given up, month by month."""
    from demurly.domain.collections import collections

    payload = collections(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        months=months,
        customer_code=customer_code,
    )
    if top is not None and top <= 0:
        from demurly.specs.errors import DemurlyError, ErrorCode

        raise DemurlyError(ErrorCode.INVALID_VALUE, "top must be at least one", field="top")
    if by_segment:
        text = table(payload["by_segment"], ["segment", "billed", "collected", "collection_pct"])
    elif by_customer:
        per_customer = payload["by_customer"] if top is None else payload["by_customer"][:top]
        text = table(per_customer, ["customer", "billed", "collected", "collection_pct"])
    else:
        text = table(
            payload["rows"],
            [
                "month",
                "billed",
                "collected",
                "written_off",
                "promised",
                "promises_kept",
                "collection_pct",
            ],
        )
        text += "\n" + table(
            payload["by_customer"], ["customer", "billed", "collected", "collection_pct"]
        )
    text += f"\nbilled\t{payload['billed']}\ncollected\t{payload['collected']}"
    text += f"\ncollection_pct\t{payload['collection_pct']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("dso")
@as_of_option
@customer_option
@click.option("--days", default=90, show_default=True, type=int, help="The window to measure.")
@click.option("--trend", "trend_months", default=0, type=int, help="Measure the last N months.")
@click.option(
    "--by-segment",
    "by_segment",
    is_flag=True,
    help="Measure each customer segment instead of each customer.",
)
@click.option("--top", "top", default=None, type=int, help="Only the slowest N accounts.")
@click.pass_obj
def report_dso(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    days: int,
    trend_months: int,
    by_segment: bool,
    top: int | None,
) -> None:
    """Days sales outstanding: how long the book takes to pay."""
    from demurly.domain.dso import dso, dso_trend

    if trend_months:
        trend = dso_trend(
            runtime.open(),
            as_of=as_of or reporting.today().isoformat(),
            months=trend_months,
            days=days,
            customer_code=customer_code,
        )
        text = table(trend["points"], ["month", "billed", "outstanding", "dso_days"])
        text += f"\nchange\t{trend['change']}"
        text += filters(trend, "customer")
        emit(trend, as_json=runtime.as_json, text=text)
        return
    payload = dso(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        days=days,
        customer_code=customer_code,
    )
    if by_segment:
        text = table(
            payload["segments"], ["segment", "customers", "billed", "outstanding", "dso_days"]
        )
    else:
        slowest = sorted(payload["customers"], key=lambda row: -float(row["dso_days"] or 0.0))
        if top is not None:
            if top <= 0:
                raise click.BadParameter("top must be at least one")
            slowest = slowest[:top]
            text = table(slowest, ["customer", "billed", "outstanding", "dso_days"])
            text += f"\nshowing\t{len(slowest)}\tof {len(payload['customers'])}"
            text += f"\nbilled\t{payload['billed']}\noutstanding\t{payload['outstanding']}"
            text += f"\ndso_days\t{payload['dso_days']}"
            text += filters(payload, "customer")
            emit(payload, as_json=runtime.as_json, text=text)
            return
        text = table(slowest, ["customer", "billed", "outstanding", "dso_days"])
    text += f"\nbilled\t{payload['billed']}\noutstanding\t{payload['outstanding']}"
    text += f"\ndso_days\t{payload['dso_days']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("promises")
@as_of_option
@customer_option
@click.option(
    "--late-only",
    "late_only",
    is_flag=True,
    help="List only the promises whose date has passed.",
)
@click.option(
    "--min-age",
    "min_age",
    default=None,
    type=int,
    help="Only the promises whose date passed this many days ago or more.",
)
@click.option(
    "--by-segment",
    "by_segment",
    is_flag=True,
    help="Read the promises per segment instead of per customer.",
)
@click.pass_obj
def report_promises(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    late_only: bool,
    min_age: int | None,
    by_segment: bool,
) -> None:
    """What customers promised to pay, what is late, and how often it held."""
    from demurly.domain.promises import promise_summary

    payload = promise_summary(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        customer_code=customer_code,
        min_age=min_age,
    )
    listed = payload["late"] if late_only else payload["standing"]
    if by_segment:
        text = table(payload["by_segment"], ["segment", "promised", "late", "unchased_promises"])
    else:
        text = table(
            payload["by_customer"],
            ["customer", "standing", "late", "amount", "kept", "broken", "kept_share"],
        )
    text += "\n" + table(
        listed, ["id", "invoice", "customer", "promised_on", "amount", "days_left"]
    )
    text += f"\npromised\t{payload['promised']}"
    text += "\n" + table(payload["ageing"], ["band", "promises", "amount"])
    text += f"\nlate\t{len(payload['late'])}\nlate_total\t{payload['late_total']}"
    text += f"\nkept\t{payload['kept']}\nbroken\t{payload['broken']}"
    if payload["due_soon"]:
        text += "\n" + table(payload["due_soon"], ["id", "invoice", "promised_on", "amount"])
    if payload["kept_pct"] is not None:
        text += f"\nkept_pct\t{payload['kept_pct']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("promise-extensions")
@click.option("--by-month", "by_month", is_flag=True, help="Read the moves month by month.")
@click.option(
    "--min-extensions",
    "min_extensions",
    default=1,
    show_default=True,
    help="Only promises moved this often.",
)
@click.pass_obj
def report_promise_extensions(runtime: Runtime, min_extensions: int, by_month: bool) -> None:
    """Promises that moved, how often, and who moved them."""
    from demurly.domain.promise_extensions import promise_extensions

    payload = promise_extensions(runtime.open(), min_extensions=min_extensions)
    text = table(
        payload["promises"],
        ["promise", "invoice", "customer", "amount", "extensions", "last_to", "state"],
    )
    if by_month:
        text += "\n" + table(payload["by_month"], ["month", "promises", "moves"])
    else:
        text += "\n" + table(payload["by_customer"], ["customer", "promises", "moves"])
    text += f"\npromises\t{payload['count']}\tmoves {payload['moves']}"
    text += f"\nmoved more than once\t{payload['repeated']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("promise-breaks")
@click.option("--by-month", "by_month", is_flag=True, help="Read the breaks month by month.")
@click.pass_obj
def report_promise_breaks(runtime: Runtime, by_month: bool) -> None:
    """The broken promises by the reason the customer gave."""
    from demurly.domain.promise_break_reasons import promise_break_reasons

    payload = promise_break_reasons(runtime.open())
    text = table(payload["reasons"], ["reason", "promises", "customers", "amount"])
    if by_month:
        text += "\n" + table(payload["by_month"], ["month", "promises", "amount"])
    else:
        text += "\n" + table(payload["by_customer"], ["customer", "broken", "amount"])
    text += f"\nbroken\t{payload['count']}\tamount {payload['amount']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("unchased-breaks")
@as_of_option
@click.option("--by-month", "by_month", is_flag=True, help="Read the breaks month by month.")
@click.pass_obj
def report_unchased_breaks(runtime: Runtime, as_of: str | None, by_month: bool) -> None:
    """Broken promises the desk never chased."""
    from demurly.domain.unchased_breaks import unchased_breaks

    payload = unchased_breaks(runtime.open(), as_of=as_of or reporting.today().isoformat())
    text = table(
        payload["breaks"],
        ["promise", "invoice", "customer", "promised_on", "broken_on", "days_late", "amount"],
    )
    if by_month:
        text += "\n" + table(payload["by_month"], ["month", "promises", "amount"])
    else:
        text += "\n" + table(payload["by_customer"], ["customer", "promises", "amount"])
    text += f"\nunchased\t{payload['count']}\tamount {payload['amount']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("promise-lateness")
@click.option("--by-month", "by_month", is_flag=True, help="Read the kept promises month by month.")
@click.pass_obj
def report_promise_lateness(runtime: Runtime, by_month: bool) -> None:
    """Promises that were kept, by how late the money actually arrived."""
    from demurly.domain.promise_lateness import promise_lateness

    payload = promise_lateness(runtime.open())
    text = table(payload["bands"], ["band", "promises", "amount"])
    if by_month:
        text += "\n" + table(
            payload["by_month"], ["month", "kept", "late", "late_share", "average_late_days"]
        )
    else:
        text += "\n" + table(
            payload["by_customer"], ["customer", "kept", "average_late_days", "worst_days"]
        )
    text += f"\nkept\t{payload['count']}\tlate {payload['late']}\tshare {payload['late_share']}%"
    text += f"\naverage lateness\t{payload['average_late_days']} days"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("promise-amount-mix")
@click.pass_obj
def report_promise_amount_mix(runtime: Runtime) -> None:
    """Promises read by the money each one was for."""
    from demurly.domain.promise_amount_mix import promise_amount_mix

    payload = promise_amount_mix(runtime.open())
    text = table(payload["bands"], ["band", "promises", "amount", "kept_share", "share"])
    text += f"\npromises\t{payload['promises']}\tamount {payload['amount']}"
    text += f"\tkept {payload['kept']}\tbroken {payload['broken']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("promise-takers")
@click.pass_obj
def report_promise_takers(runtime: Runtime) -> None:
    """Who took the promises, and how many of theirs held."""
    from demurly.domain.promise_takers import promise_takers

    payload = promise_takers(runtime.open())
    text = table(
        payload["takers"],
        ["taken_by", "promises", "kept", "broken", "open", "kept_share", "amount"],
    )
    text += f"\npromises\t{payload['promises']}\tkept {payload['kept_share']}%"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("time-bar")
@as_of_option
@customer_option
@click.option(
    "--closing-within",
    "closing_within",
    default=None,
    type=int,
    help="Also list windows this close.",
)
@click.option(
    "--by-segment",
    "by_segment",
    is_flag=True,
    help="Roll the claimable money up by segment.",
)
@click.pass_obj
def report_time_bar(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    closing_within: int | None,
    by_segment: bool,
) -> None:
    """Unbilled periods against each customer's claim window."""
    payload = receivables.time_bar(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        customer_code=customer_code,
        closing_within=closing_within,
    )
    if by_segment:
        text = table(payload["by_segment"], ["segment", "amount"])
    else:
        text = table(
            payload["open"],
            ["customer", "container", "charge_kind", "closed_on", "days_since_close", "days_left"],
        )
    text += f"\nclosing_soon\t{len(payload['closing_soon'])}\tbarred\t{len(payload['barred'])}"
    if payload["barred"]:
        text += "\n" + table(payload["barred"], ["customer", "container", "closed_on", "amount"])
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("late-vs-terms")
@as_of_option
@customer_option
@click.option("--min-days", "min_days", default=0, show_default=True, help="Only the slower ones.")
@click.option("--by-segment", "by_segment", is_flag=True, help="Read the lateness per trade.")
@click.pass_obj
def report_late_vs_terms(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    min_days: int,
    by_segment: bool,
) -> None:
    """Outstanding money measured against each account's own terms."""
    from demurly.domain.receivables import late_against_terms
    from demurly.domain.reporting import today

    payload = late_against_terms(
        runtime.open(),
        as_of=as_of or today().isoformat(),
        min_days=min_days,
        customer_code=customer_code,
    )
    if by_segment:
        text = table(
            payload["by_segment"],
            ["segment", "accounts", "over_terms", "worst_days", "outstanding"],
        )
    else:
        text = table(
            payload["accounts"],
            [
                "customer",
                "terms_days",
                "oldest_days_late",
                "days_over_terms",
                "outstanding",
                "reading",
            ],
        )
    text += f"\naccounts\t{payload['count']}\tover terms {payload['over_terms']}"
    text += f"\noutstanding\t{payload['outstanding']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("chase-effect")
@click.option("--since", "since", default=None, help="Only chases made on or after this day.")
@customer_option
@click.option("--by-customer", "by_customer", is_flag=True, help="Read the chases per account.")
@click.option("--by-month", "by_month", is_flag=True, help="Read the chases month by month.")
@click.pass_obj
def report_chase_effect(
    runtime: Runtime,
    since: str | None,
    customer_code: str | None,
    by_customer: bool,
    by_month: bool,
) -> None:
    """Whether chasing a promise actually brings the money in."""
    from demurly.domain.chase_effect import chase_effect

    payload = chase_effect(runtime.open(), since=since, customer_code=customer_code)
    if by_month:
        text = table(payload["by_month"], ["chased_month", "chases", "kept", "broken", "collected"])
    elif by_customer:
        text = table(
            payload["by_customer"], ["customer", "chases", "kept", "kept_share", "collected"]
        )
    else:
        text = table(
            payload["by_channel"],
            ["channel", "chases", "kept", "broken", "kept_share", "collected"],
        )
        text += "\n" + table(
            payload["by_actor"], ["by", "chases", "kept", "kept_share", "collected"]
        )
    text += f"\nchases\t{payload['count']}\twaiting {payload['waiting']}"
    text += f"\nkept\t{payload['kept_share']}%\tcollected {payload['collected']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


COMMANDS: tuple[click.Command, ...] = (
    report_promise_kept_days,
    report_payment_frequency,
    report_collections,
    report_dso,
    report_promises,
    report_promise_extensions,
    report_promise_breaks,
    report_unchased_breaks,
    report_promise_lateness,
    report_promise_amount_mix,
    report_promise_takers,
    report_time_bar,
    report_late_vs_terms,
    report_chase_effect,
)
