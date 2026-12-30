"""One box in ten is an exception; a third of them is a rule."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.stop_coverage import stop_coverage
from demurly.domain.stops import record_stop
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def test_a_box_with_no_stop_leaves_the_coverage_empty(db: Database, world: World) -> None:
    ship(db, world)
    payload = stop_coverage(db)
    assert payload["count"] == 1
    assert payload["stopped"] == 0
    assert payload["untouched"] == 1
    assert payload["coverage"] == 0.0


def test_a_stopped_box_covers_the_fleet(db: Database, world: World) -> None:
    ship(db, world)
    record_stop(
        db,
        actor="gatehouse",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
        start_on="2026-01-06",
        end_on="2026-01-08",
        reason="terminal closure",
    )
    payload = stop_coverage(db)
    assert payload["stopped"] == 1
    assert payload["coverage"] == 100.0
    assert payload["days"] == 3
    assert payload["containers"][0]["container"] == world.container
    assert payload["containers"][0]["stops"] == 1
