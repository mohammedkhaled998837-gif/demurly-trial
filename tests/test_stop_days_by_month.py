"""A month with twice the usual stopped days is a month something changed."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.stop_days_by_month import stop_days_by_month
from demurly.domain.stops import record_stop
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _stop(db: Database, world: World, *, start_on: str, end_on: str) -> None:
    record_stop(
        db,
        actor="gatehouse",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
        start_on=start_on,
        end_on=end_on,
        reason="terminal closure",
    )


def test_the_month_carries_its_stops_and_days(db: Database, world: World) -> None:
    ship(db, world)
    _stop(db, world, start_on="2026-01-06", end_on="2026-01-08")
    payload = stop_days_by_month(db)
    assert payload["count"] == 1
    entry = payload["months"][0]
    assert entry["month"] == "2026-01"
    assert entry["stops"] == 1
    assert entry["days"] == 3
    assert entry["average_days"] == 3.0
    assert payload["busiest_month"] == "2026-01"


def test_two_stops_in_one_month_are_one_line(db: Database, world: World) -> None:
    ship(db, world)
    _stop(db, world, start_on="2026-01-06", end_on="2026-01-06")
    _stop(db, world, start_on="2026-01-09", end_on="2026-01-10")
    payload = stop_days_by_month(db)
    assert payload["count"] == 1
    assert payload["stops"] == 2
    assert payload["days"] == 3
    assert payload["months"][0]["average_days"] == 1.5
