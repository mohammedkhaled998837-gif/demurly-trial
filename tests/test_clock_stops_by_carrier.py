"""One carrier taking most of the stopped days is a conversation."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.clock_stops_by_carrier import clock_stops_by_carrier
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


def test_the_carrier_of_the_box_carries_the_stop(db: Database, world: World) -> None:
    ship(db, world)
    _stop(db, world, start_on="2026-01-06", end_on="2026-01-08")
    payload = clock_stops_by_carrier(db)
    assert payload["count"] == 1
    entry = payload["carriers"][0]
    assert entry["carrier"] == world.carrier
    assert entry["stops"] == 1
    assert entry["days"] == 3
    assert entry["containers"] == 1
    assert entry["share_of_days"] == 100.0


def test_two_stops_on_one_box_stay_one_line(db: Database, world: World) -> None:
    ship(db, world)
    _stop(db, world, start_on="2026-01-06", end_on="2026-01-07")
    _stop(db, world, start_on="2026-01-09", end_on="2026-01-10")
    payload = clock_stops_by_carrier(db)
    entry = payload["carriers"][0]
    assert entry["stops"] == 2
    assert entry["days"] == 4
    assert entry["average_days"] == 2.0
    assert payload["days"] == 4
