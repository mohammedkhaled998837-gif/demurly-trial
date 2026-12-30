"""The tariff reports: what each rate covers, gives away and turns."""

from __future__ import annotations

import click

from demurly.cli.main import Runtime
from demurly.cli.options import as_of_option
from demurly.cli.render import emit, table
from demurly.domain import reporting


@click.command("tariff-gaps")
@click.pass_obj
def report_tariff_gaps(runtime: Runtime) -> None:
    """Clock combinations on live bookings that no tariff prices."""
    from demurly.domain.tariff_gaps import tariff_gaps

    payload = tariff_gaps(runtime.open())
    text = table(
        payload["gaps"],
        ["carrier", "container_type", "kind", "bookings", "customers"],
    )
    text += f"\ngaps\t{payload['count']}\tbookings {payload['bookings']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("tariff-zero-rates")
@click.pass_obj
def report_tariff_zero_rates(runtime: Runtime) -> None:
    """Active tariffs with a tier that prices a day at nothing."""
    from demurly.domain.tariff_zero_rates import tariff_zero_rates

    payload = tariff_zero_rates(runtime.open())
    text = table(
        payload["tariffs"],
        ["tariff", "carrier", "container_type", "kind", "free_days", "tiers"],
    )
    text += "\n" + table(payload["by_carrier"], ["carrier", "tariffs"])
    text += f"\ntariffs\t{payload['count']}\tzero tiers {payload['tiers']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("tariff-usage")
@click.pass_obj
def report_tariff_usage(runtime: Runtime) -> None:
    """Which tariffs actually price the book."""
    from demurly.domain.tariff_usage import tariff_usage

    payload = tariff_usage(runtime.open())
    text = table(
        payload["tariffs"],
        ["tariff", "periods", "billable_days", "amount", "share", "average"],
    )
    text += (
        f"\ntariffs\t{payload['count']}\tperiods {payload['periods']}\tamount {payload['amount']}"
    )
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("stale-tariffs")
@as_of_option
@click.option("--days", default=365, show_default=True, type=int, help="How old a price has to be.")
@click.pass_obj
def report_stale_tariffs(runtime: Runtime, as_of: str | None, days: int) -> None:
    """Active tariffs the desk has not looked at in a year."""
    from demurly.domain.stale_tariffs import stale_tariffs

    payload = stale_tariffs(runtime.open(), as_of=as_of or reporting.today().isoformat(), days=days)
    text = table(
        payload["tariffs"],
        ["tariff", "carrier", "container_type", "kind", "free_days", "set_on", "age_days"],
    )
    text += "\n" + table(payload["by_carrier"], ["carrier", "tariffs", "oldest_days"])
    text += f"\ntariffs\t{payload['count']}\toldest {payload['oldest_days']} days"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("free-day-overrun")
@click.pass_obj
def report_free_day_overrun(runtime: Runtime) -> None:
    """Periods granted more free days than the box sat for."""
    from demurly.domain.free_day_overrun import free_day_overrun

    payload = free_day_overrun(runtime.open())
    text = table(
        payload["periods"],
        [
            "period",
            "container",
            "booking",
            "customer",
            "kind",
            "elapsed_days",
            "free_days",
            "extra_days",
        ],
    )
    text += "\n" + table(payload["by_carrier"], ["carrier", "periods", "extra_days"])
    text += f"\nperiods\t{payload['count']}\textra days {payload['extra_days']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("free-day-spread")
@click.pass_obj
def report_free_day_spread(runtime: Runtime) -> None:
    """Active tariffs with their free days against the median for the kind."""
    from demurly.domain.tariff_free_days import free_day_spread

    payload = free_day_spread(runtime.open())
    text = table(payload["kinds"], ["kind", "tariffs", "median_free_days", "most_free_days"])
    text += "\n" + table(
        payload["tariffs"],
        ["carrier", "container_type", "kind", "free_days", "median_free_days", "share_above"],
    )
    text += f"\ntariffs\t{payload['count']}\twide {payload['wide']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("tariff-version-mix")
@click.pass_obj
def report_tariff_version_mix(runtime: Runtime) -> None:
    """How many rate rows each combination carries, and how many are still live."""
    from demurly.domain.tariff_version_mix import tariff_version_mix

    payload = tariff_version_mix(runtime.open())
    text = table(payload["pairs"], ["tariff", "versions", "live", "retired", "latest_at"])
    text += f"\npairs\t{payload['count']}\tversions {payload['versions']}"
    text += f"\tlive {payload['live']}\tdoubled {payload['doubled']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("free-day-utilisation")
@click.pass_obj
def report_free_day_utilisation(runtime: Runtime) -> None:
    """The clocks the free days swallowed whole."""
    from demurly.domain.free_day_utilisation import free_day_utilisation

    payload = free_day_utilisation(runtime.open())
    text = table(
        payload["kinds"],
        ["kind", "periods", "fully_free", "free_share", "free_days", "swallowed_days"],
    )
    text += f"\nperiods\t{payload['periods']}\tfully free {payload['fully_free']}"
    text += f"\tshare {payload['free_share']}%"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("free-day-cost")
@click.pass_obj
def report_free_day_cost(runtime: Runtime) -> None:
    """What the free days on each kind of clock are worth."""
    from demurly.domain.free_day_cost import free_day_cost

    payload = free_day_cost(runtime.open())
    text = table(
        payload["kinds"],
        ["kind", "periods", "free_days", "billable_days", "free_share", "day_rate", "given_away"],
    )
    text += f"\nkinds\t{payload['count']}\tfree days {payload['free_days']}"
    text += f"\tgiven away {payload['given_away']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("claim-window-usage")
@click.pass_obj
def report_claim_window_usage(runtime: Runtime) -> None:
    """How much of the claim window customers actually use."""
    from demurly.domain.claim_window_usage import claim_window_usage

    payload = claim_window_usage(runtime.open())
    text = table(payload["bands"], ["band", "disputes", "amount"])
    text += "\n" + table(
        payload["claims"],
        ["dispute", "customer", "container", "period_end", "opened_on", "days_used"],
    )
    text += f"\ndisputes\t{payload['count']}\taverage days used {payload['average_days_used']}"
    text += f"\nwindow used\t{payload['window_used_share']}%"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("turn-outliers")
@click.option(
    "--factor",
    "factor",
    default=2.0,
    show_default=True,
    type=float,
    help="How many times the median counts as an outlier.",
)
@click.pass_obj
def report_turn_outliers(runtime: Runtime, factor: float) -> None:
    """Cycles that sat far longer than the book's usual turn."""
    from demurly.domain.turn_outliers import turn_outliers

    payload = turn_outliers(runtime.open(), factor=factor)
    text = table(
        payload["cycles"],
        ["booking", "container", "customer", "carrier", "discharged_on", "returned_on", "days"],
    )
    text += "\n" + table(payload["by_customer"], ["customer", "cycles", "days"])
    text += f"\nmedian\t{payload['median_days']} days"
    text += f"\noutliers\t{payload['count']}\tbookings {payload['bookings']}"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("turn-drift")
@as_of_option
@click.option(
    "--days", default=90, show_default=True, type=int, help="Length of each window measured."
)
@click.pass_obj
def report_turn_drift(runtime: Runtime, as_of: str | None, days: int) -> None:
    """Turn days per carrier this window against the one before it."""
    from demurly.domain.turn_drift import turn_drift

    payload = turn_drift(runtime.open(), as_of=as_of or reporting.today().isoformat(), days=days)
    text = table(
        payload["carriers"],
        ["carrier", "cycles_now", "average_now", "average_before", "change_days", "change_share"],
    )
    text += f"\ncarriers\t{payload['count']}\tslower {payload['slower']}"
    text += f"\nworst change\t{payload['worst_change']} days"
    emit(payload, as_json=runtime.as_json, text=text)


@click.command("zero-billed")
@click.pass_obj
def report_zero_billed(runtime: Runtime) -> None:
    """Closed clocks that ran past their free days and billed nothing."""
    from demurly.domain.zero_billed import zero_billed

    payload = zero_billed(runtime.open())
    text = table(
        payload["periods"],
        ["period", "container", "booking", "customer", "kind", "elapsed_days", "billable_days"],
    )
    text += "\n" + table(payload["by_carrier"], ["carrier", "periods", "days"])
    text += f"\nfree clocks\t{payload['count']}\tdays {payload['days']}"
    emit(payload, as_json=runtime.as_json, text=text)


COMMANDS: tuple[click.Command, ...] = (
    report_tariff_version_mix,
    report_free_day_utilisation,
    report_tariff_gaps,
    report_tariff_zero_rates,
    report_tariff_usage,
    report_stale_tariffs,
    report_free_day_overrun,
    report_free_day_spread,
    report_free_day_cost,
    report_claim_window_usage,
    report_turn_outliers,
    report_turn_drift,
    report_zero_billed,
)
