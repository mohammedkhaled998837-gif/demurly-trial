"""The desk operations reports: holds, risk, turn time and clock stops.

The
money reports live in `desk_money_report_cmds.py`; both are attached to the
report group at import time.
"""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import as_of_option, customer_option
from demurly.cli.render import emit, filters, table
from demurly.domain.money import format_cents


@click.command("dormant")
@as_of_option
@customer_option
@click.option(
    "--quiet-days", "quiet_days", default=120, show_default=True, help="Days without a bill."
)
@click.option("--by-segment", "by_segment", is_flag=True, help="Read the quiet accounts per trade.")
@click.option("--by-month", "by_month", is_flag=True, help="Read the quiet accounts by last bill.")
@click.pass_obj
def report_dormant(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    quiet_days: int,
    by_segment: bool,
    by_month: bool,
) -> None:
    """Accounts that stopped sending work, and whether they still owe."""
    from demurly.domain.dormant import dormant_accounts
    from demurly.domain.reporting import today

    payload = dormant_accounts(
        runtime.open(),
        as_of=as_of or today().isoformat(),
        quiet_days=quiet_days,
        customer_code=customer_code,
    )
    if by_month:
        text = table(payload["by_month"], ["month", "accounts", "owed"])
    elif by_segment:
        text = table(payload["by_segment"], ["segment", "accounts", "owed"])
    else:
        text = table(
            payload["accounts"], ["customer", "last_billed_on", "quiet_days", "owed", "story"]
        )
    text += f"\naccounts\t{payload['count']}\towing {payload['owing']}"
    text += f"\nowed\t{payload['owed']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("hold-history")
@as_of_option
@customer_option
@click.option("--by-reason", "by_reason", is_flag=True, help="Read the stops by why they went on.")
@click.option("--by-segment", "by_segment", is_flag=True, help="Read the stops per trade.")
@click.option("--by-month", "by_month", is_flag=True, help="Read the stops by the month placed.")
@click.option("--by-releaser", "by_releaser", is_flag=True, help="Read who lifted them.")
@click.pass_obj
def report_hold_history(
    runtime: Runtime,
    as_of: str | None,
    customer_code: str | None,
    by_reason: bool,
    by_segment: bool,
    by_month: bool,
    by_releaser: bool,
) -> None:
    """Every stop the desk placed, how long it stood, and how it came off."""
    from demurly.domain.hold_history import hold_history
    from demurly.domain.reporting import today

    payload = hold_history(
        runtime.open(), as_of=as_of or today().isoformat(), customer_code=customer_code
    )
    if by_releaser:
        text = table(
            payload["by_releaser"],
            ["released_by", "holds", "average_days", "within_week", "within_week_share"],
        )
    elif by_month:
        text = table(payload["by_month"], ["month", "holds", "open", "average_days"])
    elif by_segment:
        text = table(payload["by_segment"], ["segment", "holds", "open", "average_days"])
    elif by_reason:
        text = table(payload["by_reason"], ["reason", "holds", "open", "average_days"])
    else:
        text = table(
            payload["holds"],
            ["customer", "placed_on", "reason", "released_on", "days", "open", "released_by"],
        )
    text += f"\nholds\t{payload['count']}\tstanding {payload['standing']}"
    text += (
        f"\naverage days\t{payload['average_days']}\tlongest open {payload['longest_open_days']}"
    )
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("risk")
@as_of_option
@click.option("--watch", "watch_only", is_flag=True, help="Only the accounts worth a call.")
@click.option("--by-segment", "by_segment", is_flag=True, help="Read the scores per trade.")
@click.option("--top", "top", default=None, type=int, help="Only the worst N accounts.")
@click.pass_obj
def report_risk(
    runtime: Runtime, as_of: str | None, watch_only: bool, by_segment: bool, top: int | None
) -> None:
    """One score per account, so the desk knows who to look at first."""
    from demurly.domain.reporting import today
    from demurly.domain.risk_score import risk_scores

    payload = risk_scores(runtime.open(), as_of=as_of or today().isoformat())
    accounts = payload["accounts"]
    if watch_only:
        accounts = [row for row in accounts if float(row["score"]) >= 50]
    if top is not None:
        if top <= 0:
            raise click.BadParameter("top must be at least one")
        accounts = accounts[:top]
    if by_segment:
        text = table(
            payload["by_segment"], ["segment", "accounts", "average_score", "watch", "overdue"]
        )
    else:
        text = table(
            accounts,
            ["customer", "score", "overdue", "oldest_days", "bounces", "broken_promises", "reason"],
        )
    text += f"\naccounts\t{payload['count']}\twatch {payload['watch']}"
    text += f"\noverdue\t{format_cents(payload['overdue_cents'])}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("plan-slippage")
@as_of_option
@customer_option
@click.option("--by-month", "by_month", is_flag=True, help="Read the plan parts by due month.")
@click.pass_obj
def report_plan_slippage(
    runtime: Runtime, as_of: str | None, customer_code: str | None, by_month: bool
) -> None:
    """Whether the parts of an agreed plan arrive on the day they were agreed for."""
    from demurly.domain.plan_slippage import plan_slippage
    from demurly.domain.reporting import today

    payload = plan_slippage(
        runtime.open(), as_of=as_of or today().isoformat(), customer_code=customer_code
    )
    if by_month:
        text = table(payload["by_month"], ["month", "parts", "paid", "on_time_share", "late_today"])
    else:
        text = table(
            payload["by_customer"],
            ["customer", "parts", "paid", "on_time_share", "average_late_days", "late_today"],
        )
    text += "\n" + table(
        payload["parts"], ["invoice", "due_on", "settled_on", "days_late", "amount", "state"]
    )
    text += f"\npaid\t{payload['paid']}\ton time {payload['on_time_share']}%"
    text += f"\naverage late\t{payload['average_late_days']} days"
    text += f"\nlate today\t{payload['late_today_amount']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("container-turn")
@customer_option
@click.option("--since", "since", default=None, help="Only bookings opened on or after this day.")
@click.option("--by-month", "by_month", is_flag=True, help="Read the turn month by month.")
@click.option("--by-segment", "by_segment", is_flag=True, help="Read the turn per trade.")
@click.pass_obj
def report_container_turn(
    runtime: Runtime,
    customer_code: str | None,
    since: str | None,
    by_month: bool,
    by_segment: bool,
) -> None:
    """How long the boxes stay against the free time they had."""
    from demurly.domain.container_turn import container_turn

    payload = container_turn(runtime.open(), customer_code=customer_code, since=since)
    if by_segment:
        text = table(payload["by_segment"], ["segment", "cycles", "average_days", "charged_share"])
    elif by_month:
        text = table(payload["by_month"], ["month", "cycles", "average_days", "charged_share"])
    else:
        text = table(
            payload["by_customer"],
            ["customer", "cycles", "open", "average_days", "days_over_free", "charged_share"],
        )
    text += "\n" + table(
        payload["by_carrier"], ["carrier", "cycles", "open", "average_days", "charged_share"]
    )
    text += f"\ncycles\t{payload['count']}\topen {payload['open']}\twaiting {payload['waiting']}"
    text += f"\naverage days\t{payload['average_days']}\tcharged {payload['charged_share']}%"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("clock-stops")
@click.option("--since", "since", default=None, help="Only stops starting on or after this day.")
@click.option("--min-days", "min_days", default=1, show_default=True, help="Only longer stops.")
@click.option("--by-carrier", "by_carrier", is_flag=True, help="Read the stops per carrier.")
@click.option("--by-month", "by_month", is_flag=True, help="Read the stops by the month started.")
@click.pass_obj
def report_clock_stops(
    runtime: Runtime, since: str | None, min_days: int, by_carrier: bool, by_month: bool
) -> None:
    """The days the clocks were stopped, by reason, account and recorder."""
    from demurly.domain.clock_stop_report import clock_stop_report

    payload = clock_stop_report(runtime.open(), since=since, min_days=min_days)
    text = table(payload["by_reason"], ["reason", "stops", "containers", "days", "average_days"])
    if by_month:
        text += "\n" + table(payload["by_month"], ["month", "stops", "days", "average_days"])
    elif by_carrier:
        text += "\n" + table(payload["by_carrier"], ["carrier", "stops", "days", "average_days"])
    else:
        text += "\n" + table(payload["by_customer"], ["customer", "stops", "days"])
    text += "\n" + table(payload["by_recorder"], ["recorded_by", "stops", "days"])
    text += f"\nstops\t{payload['count']}\tdays {payload['days']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("stop-overlaps")
@click.pass_obj
def report_stop_overlaps(runtime: Runtime) -> None:
    """Stops whose days run into each other on the same clock."""
    from demurly.domain.stop_overlaps import stop_overlaps

    payload = stop_overlaps(runtime.open())
    text = table(
        payload["overlaps"],
        [
            "container",
            "booking",
            "kind",
            "customer",
            "first_span",
            "second_span",
            "shared_days",
        ],
    )
    text += f"\noverlaps\t{payload['count']}\tdays {payload['days']}\tclocks {payload['clocks']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("billing-lag")
@customer_option
@click.option("--min-days", "min_days", default=0, show_default=True, help="Only slower bills.")
@click.option("--by-month", "by_month", is_flag=True, help="Read the lag by the month billed.")
@click.pass_obj
def report_billing_lag(
    runtime: Runtime, customer_code: str | None, min_days: int, by_month: bool
) -> None:
    """How long the desk takes to bill work it has already finished."""
    from demurly.domain.billing_lag import billing_lag

    payload = billing_lag(runtime.open(), customer_code=customer_code, min_days=min_days)
    if by_month:
        text = table(payload["by_month"], ["month", "periods", "waiting", "average_days", "amount"])
    else:
        text = table(
            payload["by_customer"], ["customer", "periods", "waiting", "average_days", "amount"]
        )
    text += "\n" + table(
        payload["periods"], ["customer", "container", "kind", "end_on", "issued_on", "days"]
    )
    text += f"\nperiods\t{payload['count']}\twaiting {payload['waiting']}"
    text += f"\naverage days\t{payload['average_days']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("carrier-scorecard")
@click.option("--since", "since", default=None, help="Only bookings opened on or after this day.")
@click.pass_obj
def report_carrier_scorecard(runtime: Runtime, since: str | None) -> None:
    """What each carrier costs the desk: days billed, money, and arguments."""
    from demurly.domain.carrier_scorecard import carrier_scorecard

    payload = carrier_scorecard(runtime.open(), since=since)
    text = table(
        payload["carriers"],
        [
            "carrier",
            "bookings",
            "containers",
            "average_days",
            "billed",
            "free_days_granted",
            "disputes",
            "waived",
            "waived_share",
        ],
    )
    text += f"\nbilled\t{payload['billed']}\twaived {payload['waived']}"
    text += f"\ndisputes\t{payload['disputes']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("dispute-outcomes")
@click.option("--since", "since", default=None, help="Only disputes decided on or after this day.")
@customer_option
@click.option("--by-actor", "by_actor", is_flag=True, help="Read the decisions per person.")
@click.option("--by-carrier", "by_carrier", is_flag=True, help="Read the disputes per carrier.")
@click.option("--by-month", "by_month", is_flag=True, help="Read the disputes by opening month.")
@click.pass_obj
def report_dispute_outcomes(
    runtime: Runtime,
    since: str | None,
    customer_code: str | None,
    by_actor: bool,
    by_carrier: bool,
    by_month: bool,
) -> None:
    """How the disputes ended: won, lost, given away, and how long it took."""
    from demurly.domain.dispute_outcomes import dispute_outcomes

    payload = dispute_outcomes(runtime.open(), since=since, customer_code=customer_code)
    text = table(payload["by_outcome"], ["outcome", "disputes", "amount", "waived"])
    if by_month:
        text += "\n" + table(
            payload["by_month"], ["month", "disputes", "upheld", "upheld_share", "waived"]
        )
    elif by_carrier:
        text += "\n" + table(payload["by_carrier"], ["carrier", "disputes", "upheld", "waived"])
    elif by_actor:
        text += "\n" + table(
            payload["by_actor"], ["decided_by", "disputes", "upheld", "upheld_share", "waived"]
        )
    else:
        text += "\n" + table(
            payload["by_customer"], ["customer", "disputes", "upheld", "rejected", "waived"]
        )
    text += f"\ndecided\t{payload['count']}\topen {payload['open']}"
    text += f"\nwaived\t{payload['waived']}\taverage days {payload['average_days']}"
    text += filters(payload, "customer")
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("free-day-drift")
@click.option(
    "--since", "since", default=None, help="Only adjustments granted on or after this day."
)
@click.option("--min-days", "min_days", default=1, show_default=True, help="Only bigger grants.")
@click.option("--by-customer", "by_customer", is_flag=True, help="Read the grants per account.")
@click.option("--by-month", "by_month", is_flag=True, help="Read the grants month by month.")
@click.option("--by-recorder", "by_recorder", is_flag=True, help="Read who granted them.")
@click.pass_obj
def report_free_day_drift(
    runtime: Runtime,
    since: str | None,
    min_days: int,
    by_customer: bool,
    by_month: bool,
    by_recorder: bool,
) -> None:
    """The free time granted past the tariff, by carrier and by reason."""
    from demurly.domain.free_day_drift import free_day_drift

    payload = free_day_drift(runtime.open(), since=since, min_days=min_days)
    text = table(payload["by_carrier"], ["carrier", "adjustments", "bookings", "days", "value"])
    if by_recorder:
        text += "\n" + table(payload["by_recorder"], ["granted_by", "adjustments", "days", "value"])
    elif by_month:
        text += "\n" + table(payload["by_month"], ["month", "adjustments", "days", "value"])
    elif by_customer:
        text += "\n" + table(payload["by_customer"], ["customer", "adjustments", "days", "value"])
    else:
        text += "\n" + table(payload["by_reason"], ["reason", "adjustments", "days", "value"])
    text += f"\ndays\t{payload['days']}\tvalue {payload['value']}"
    emit(payload, as_json=runtime.as_json, text=text)


COMMANDS: tuple[click.Command, ...] = (
    report_stop_overlaps,
    report_dormant,
    report_hold_history,
    report_risk,
    report_plan_slippage,
    report_container_turn,
    report_clock_stops,
    report_billing_lag,
    report_carrier_scorecard,
    report_dispute_outcomes,
    report_free_day_drift,
)
