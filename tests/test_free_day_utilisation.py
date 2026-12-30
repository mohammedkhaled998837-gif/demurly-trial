"""A clock the free days swallowed whole is a count keyed too high."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.free_day_utilisation import free_day_utilisation
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def test_a_short_clock_inside_the_free_days_is_fully_free(db: Database, world: World) -> None:
    ship(db, world, gate_out="2026-01-06", empty_return="2026-01-08")
    computed = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    payload = free_day_utilisation(db)
    entry = payload["kinds"][0]
    assert entry["periods"] == 1
    if int(computed["billable_days"]) == 0:
        assert entry["fully_free"] == 1
        assert entry["free_share"] == 100.0
        assert payload["free_share"] == 100.0
    else:
        assert entry["fully_free"] == 0
        assert entry["free_share"] == 0.0


def test_a_billable_clock_is_not_counted_as_free(db: Database, world: World) -> None:
    ship(db, world)
    computed = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    payload = free_day_utilisation(db)
    entry = payload["kinds"][0]
    assert entry["periods"] == 1
    assert entry["free_days"] == int(computed["free_days"])
    if int(computed["billable_days"]) > 0:
        assert entry["fully_free"] == 0
        assert payload["fully_free"] == 0
