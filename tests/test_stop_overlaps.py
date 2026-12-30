"""Two stops over the same wait are one wait billed twice."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.stop_overlaps import stop_overlaps
from demurly.domain.stops import record_stop
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database

_SHIPPED: set[str] = set()


def _stop(db: Database, world: World, *, start_on: str, end_on: str, reason: str) -> None:
    if str(db.path) not in _SHIPPED:
        ship(db, world)
        _SHIPPED.add(str(db.path))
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


def test_stops_that_touch_are_counted_as_overlapping(db: Database, world: World) -> None:
    """A stop that starts on the day the last one ended counts that day twice."""
    _stop(db, world, start_on="2026-01-06", end_on="2026-01-09", reason="terminal closure")
    _stop(db, world, start_on="2026-01-09", end_on="2026-01-12", reason="customs hold")
    payload = stop_overlaps(db)
    assert payload["count"] == 1
    assert payload["overlaps"][0]["shared_days"] == 1
    assert payload["overlaps"][0]["first_reason"] == "terminal closure"
    assert payload["overlaps"][0]["second_reason"] == "customs hold"


def test_stops_that_stand_apart_are_left_alone(db: Database, world: World) -> None:
    """A gap between two stops is the clock running, which is what it is there for."""
    _stop(db, world, start_on="2026-01-06", end_on="2026-01-08", reason="terminal closure")
    _stop(db, world, start_on="2026-01-10", end_on="2026-01-12", reason="customs hold")
    payload = stop_overlaps(db)
    assert payload["count"] == 0
    assert payload["days"] == 0


def test_a_long_overlap_counts_every_shared_day(db: Database, world: World) -> None:
    """The days the later stop takes from the earlier one are the days to fix."""
    _stop(db, world, start_on="2026-01-06", end_on="2026-01-15", reason="terminal closure")
    _stop(db, world, start_on="2026-01-09", end_on="2026-01-12", reason="customs hold")
    payload = stop_overlaps(db)
    assert payload["overlaps"][0]["shared_days"] == 7
    assert payload["days"] == 7
