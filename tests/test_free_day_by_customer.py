"""Twice the median is a term nobody wrote down."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.free_day_by_customer import free_day_by_customer
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def test_one_account_against_itself_is_the_median(db: Database, world: World) -> None:
    ship(db, world)
    computed = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    payload = free_day_by_customer(db)
    assert payload["count"] == 1
    entry = payload["accounts"][0]
    assert entry["customer"] == world.customer
    assert entry["free_days"] == int(computed["free_days"])
    assert entry["times_median"] == 1.0
    assert payload["median_free_days"] == float(computed["free_days"])
    assert payload["over_median"] == 0


def test_both_kinds_land_on_the_one_account(db: Database, world: World) -> None:
    ship(db, world)
    free = 0
    for kind in (ChargeKind.DEMURRAGE, ChargeKind.DETENTION):
        computed = compute_period(
            db,
            actor="desk",
            container_number=world.container,
            booking_code=world.booking,
            kind=kind,
        )
        free += int(computed["free_days"])
    payload = free_day_by_customer(db)
    assert payload["count"] == 1
    assert payload["accounts"][0]["periods"] == 2
    assert payload["free_days"] == free
