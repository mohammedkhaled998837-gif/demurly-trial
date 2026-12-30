"""A stop before the box landed grants days the clock never ran."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.stop_backdating import stop_backdating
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


def test_a_stop_inside_the_cycle_is_left_alone(db: Database, world: World) -> None:
    ship(db, world)
    _stop(db, world, start_on="2026-01-06", end_on="2026-01-09")
    assert stop_backdating(db)["count"] == 0


def test_a_stop_starting_before_the_discharge_is_named(db: Database, world: World) -> None:
    """A date before the box came off the ship is either wrong or carried over."""
    ship(db, world)
    _stop(db, world, start_on="2026-01-02", end_on="2026-01-06")
    payload = stop_backdating(db)
    assert payload["count"] == 1
    entry = payload["stops"][0]
    assert entry["container"] == world.container
    assert entry["discharged_on"] == "2026-01-05"
    assert entry["days_before"] == 3
    assert payload["by_recorder"][0]["recorded_by"] == "gatehouse"
