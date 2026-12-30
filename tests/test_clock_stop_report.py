"""The days the clocks were stopped, and what the desk gave up by stopping them."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.clock_stop_report import clock_stop_report
from demurly.domain.stops import record_stop
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _stop(db: Database, world: World, *, start_on: str, end_on: str, reason: str) -> None:
    ship(db, world)
    record_stop(
        db,
        actor="gatehouse",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
        start_on=start_on,
        end_on=end_on,
        reason=reason,
    )


def test_a_stop_is_counted_with_the_days_it_covered(db: Database, world: World) -> None:
    _stop(db, world, start_on="2026-01-06", end_on="2026-01-09", reason="terminal closure")
    payload = clock_stop_report(db)
    assert payload["count"] == 1
    assert payload["days"] == 3
    assert payload["by_reason"][0]["reason"] == "terminal closure"
    assert payload["by_reason"][0]["average_days"] == 3.0


def test_the_same_reason_twice_is_one_finding(db: Database, world: World) -> None:
    """Three words typed for every late container is a waiver wearing another name."""
    _stop(db, world, start_on="2026-01-06", end_on="2026-01-08", reason="Customs Hold")
    payload = clock_stop_report(db)
    assert len(payload["by_reason"]) == 1
    assert payload["by_reason"][0]["reason"] == "customs hold"
    assert payload["by_reason"][0]["stops"] == 1


def test_who_recorded_the_stop_is_answered(db: Database, world: World) -> None:
    _stop(db, world, start_on="2026-01-06", end_on="2026-01-09", reason="terminal closure")
    payload = clock_stop_report(db)
    assert payload["by_recorder"][0]["recorded_by"] == "gatehouse"
    assert payload["by_recorder"][0]["days"] == 3


def test_short_stops_can_be_left_out(db: Database, world: World) -> None:
    _stop(db, world, start_on="2026-01-06", end_on="2026-01-07", reason="terminal closure")
    assert clock_stop_report(db, min_days=2)["by_reason"] == []


def test_the_stops_can_be_read_per_carrier(db: Database, world: World) -> None:
    """Which carrier's trade stops the clocks is a fact about that trade."""
    _stop(db, world, start_on="2026-01-06", end_on="2026-01-09", reason="terminal closure")
    payload = clock_stop_report(db)
    carrier = payload["by_carrier"][0]
    assert carrier["carrier"] == world.carrier
    assert carrier["days"] == 3


def test_the_stops_are_read_by_the_month_they_started(db: Database, world: World) -> None:
    """A month the clocks were stopped through is a month the desk gave away."""
    _stop(db, world, start_on="2026-01-06", end_on="2026-01-09", reason="terminal closure")
    payload = clock_stop_report(db)
    month = payload["by_month"][0]
    assert month["month"] == "2026-01"
    assert month["stops"] == 1
    assert month["days"] == 3
    assert main(["--db", str(db.path), "report", "clock-stops", "--by-month"]) == 0
