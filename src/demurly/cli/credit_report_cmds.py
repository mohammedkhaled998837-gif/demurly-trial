"""The credit desk's reports: the review, the day's calls and the part-paid gaps.

These three answer the questions a controller asks in the morning rather than the
ones a month-end pack asks, so they live apart from the operational desk reports
even though they are attached to the same group.
"""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import as_of_option, customer_option
from demurly.cli.render import emit, filters, table, unused_lines
from demurly.domain import reporting


@click.command("credit-review")
@as_of_option
@customer_option
@click.option(
    "--only",
    "only",
    default=None,
    type=click.Choice(("hold", "watch", "ok")),
    help="Show only the accounts with this verdict.",
)
@click.option(
    "--by-segment",
    "by_segment",
    is_flag=True,
    help="Count the verdicts per segment instead of listing accounts.",
)
@click.pass_obj
def report_credit_review(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    only: str | None,
    by_segment: bool,
) -> None:
    """One line per account: owed, promised, late, provided, and the verdict."""
    from demurly.domain.credit_reporting import credit_review

    payload = credit_review(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        customer_code=customer_code,
        only=only,
    )
    if by_segment:
        text = table(payload["by_segment"], ["segment", "accounts", "holds", "watches", "ok"])
        text += f"\nholds\t{','.join(payload['holds']) or 'none'}"
        text += f"\nwatches\t{','.join(payload['watches']) or 'none'}"
        emit(payload, as_json=runtime.as_json, text=text)
        if payload["holds"]:
            raise SystemExit(1)
        return
    text = table(
        payload["customers"],
        [
            "customer",
            "outstanding",
            "promised",
            "late",
            "provision",
            "dso_days",
            "held",
            "days_held",
            "verdict",
        ],
    )
    text += f"\nholds\t{','.join(payload['holds']) or 'none'}"
    text += f"\nwatches\t{','.join(payload['watches']) or 'none'}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)
    if payload["holds"]:
        raise SystemExit(1)


@click.command("call-list")
@as_of_option
@customer_option
@click.option("--limit", default=20, show_default=True, type=int, help="How many calls to list.")
@click.option(
    "--min-amount", "min_amount", default="0.00", show_default=True, help="Only bigger accounts."
)
@click.option(
    "--by-segment",
    "by_segment",
    is_flag=True,
    help="Roll the calls up by segment: how much of the risk sits in each trade.",
)
@click.pass_obj
def report_call_list(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    limit: int,
    min_amount: str,
    by_segment: bool,
) -> None:
    """The accounts worth a call today, worst first."""
    from demurly.domain.call_list import call_list
    from demurly.domain.money import cents_of

    payload = call_list(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        limit=limit,
        customer_code=customer_code,
        min_amount_cents=cents_of(min_amount),
    )
    if by_segment:
        text = table(payload["by_segment"], ["segment", "late", "disputed", "uncovered"])
        text += f"\ncalls\t{payload['count']}"
        text += f"\naccounts_at_risk\t{payload['accounts_at_risk']}"
        text += f"\nlate\t{payload['late']}"
        emit(payload, as_json=runtime.as_json, text=text)
        return
    text = table(
        payload["calls"],
        [
            "customer",
            "outstanding",
            "late",
            "on_account",
            "disputed",
            "uncovered",
            "promises_late",
            "held",
            "reason",
        ],
    )
    text += f"\ncalls\t{payload['count']}"
    text += f"\naccounts_at_risk\t{payload['accounts_at_risk']}"
    text += f"\nlate\t{payload['late']}"
    text += unused_lines(payload)
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("shortfalls")
@as_of_option
@customer_option
@click.option(
    "--min-amount", "min_amount", default="0.00", show_default=True, help="Only bigger gaps."
)
@click.option(
    "--min-days",
    "min_days",
    default=0,
    show_default=True,
    type=int,
    help="Only gaps this many days past the last payment.",
)
@click.option(
    "--by-segment",
    "by_segment",
    is_flag=True,
    help="Roll the gaps up by segment instead of listing invoices.",
)
@click.pass_obj
def report_shortfalls(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    min_amount: str,
    min_days: int,
    by_segment: bool,
) -> None:
    """Invoices the money did not finish paying, biggest gap first."""
    from demurly.domain.money import cents_of
    from demurly.domain.shortfalls import shortfalls

    payload = shortfalls(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        customer_code=customer_code,
        min_amount_cents=cents_of(min_amount),
        min_days=min_days,
    )
    if by_segment:
        text = table(payload["by_segment"], ["segment", "gap", "promised", "uncovered"])
    else:
        text = table(
            payload["invoices"],
            ["number", "customer", "total", "paid", "gap", "days_since_payment", "uncovered"],
        )
    text += f"\ninvoices\t{payload['count']}"
    text += f"\ngap\t{payload['gap']}"
    text += f"\nuncovered\t{payload['uncovered']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("segments")
@as_of_option
@click.option("--days", default=90, show_default=True, type=int, help="The DSO window.")
@click.option(
    "--min-accounts",
    "min_accounts",
    default=0,
    show_default=True,
    type=int,
    help="Only the segments with at least this many accounts.",
)
@click.pass_obj
def report_segments(runtime: Runtime, as_of: str | None, days: int, min_accounts: int) -> None:
    """What each segment owes, how late it is and how fast it pays."""
    from demurly.domain.segment_report import segment_report

    payload = segment_report(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        days=days,
        min_accounts=min_accounts,
    )
    text = table(
        payload["segments"],
        [
            "segment",
            "accounts",
            "outstanding",
            "late_60",
            "dso_days",
            "promised",
            "promises_late",
            "policy_terms",
            "stopped",
        ],
    )
    text += f"\nsegments\t{payload['count']}"
    text += f"\noutstanding\t{payload['outstanding']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("dunning")
@as_of_option
@customer_option
@click.option("--min-days", "min_days", default=1, show_default=True, type=int)
@click.option(
    "--quiet-days",
    "quiet_days",
    default=0,
    show_default=True,
    type=int,
    help="Skip the customers chased more recently than this.",
)
@click.option(
    "--skip-stopped",
    "skip_stopped",
    is_flag=True,
    help="Leave out the accounts already stopped.",
)
@click.option(
    "--by-segment",
    "by_segment",
    is_flag=True,
    help="Roll the run up by segment: how many letters each trade gets.",
)
@click.option(
    "--include-planned",
    "include_planned",
    is_flag=True,
    help="Chase the invoices on a plan the customer is keeping.",
)
@click.pass_obj
def report_dunning(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    min_days: int,
    quiet_days: int,
    skip_stopped: bool,
    by_segment: bool,
    include_planned: bool,
) -> None:
    """Who gets a reminder, who gets a letter, and who gets stopped."""
    from demurly.domain.dunning import dunning

    payload = dunning(
        runtime.open(),
        as_of=as_of or reporting.today().isoformat(),
        min_days=min_days,
        customer_code=customer_code,
        include_stopped=not skip_stopped,
        quiet_days=quiet_days,
        include_planned=include_planned,
    )
    if by_segment:
        text = table(payload["by_segment"], ["segment", "invoices", "outstanding"])
    else:
        text = table(
            payload["customers"],
            [
                "customer",
                "invoices",
                "outstanding",
                "on_account",
                "oldest_days_late",
                "action",
                "days_since_chase",
            ],
        )
    text += "\n" + table(payload["actions"], ["action", "customers"])
    text += "\n" + table(
        payload["kept_plans"], ["customer", "number", "outstanding", "plan", "next_due"]
    )
    text += f"\ncustomers\t{payload['count']}"
    text += f"\non_plan\t{payload['on_plan']}"
    text += f"\noutstanding\t{payload['outstanding']}"
    text += unused_lines(payload)
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("terms-drift")
@customer_option
@click.option("--segment", "segment", default=None, help="One segment only.")
@click.pass_obj
def report_terms_drift(runtime: Runtime, customer_code: str | None, segment: str | None) -> None:
    """Customers whose terms have drifted from the trade's policy."""
    from demurly.domain.terms_drift import terms_drift

    payload = terms_drift(runtime.open(), segment=segment, customer_code=customer_code)
    text = table(
        payload["customers"],
        ["customer", "segment", "terms", "policy_terms", "credit_limit", "policy_limit"],
    )
    text += f"\ncustomers\t{payload['count']}"
    text += filters(payload, "segment")
    emit(payload, as_json=runtime.as_json, text=text)


COMMANDS: tuple[click.Command, ...] = (
    report_credit_review,
    report_call_list,
    report_shortfalls,
    report_segments,
    report_dunning,
    report_terms_drift,
)
