"""A free day is a day the clock ran and nothing was billed for."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.free_day_cost import free_day_cost
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _period(db: Database, world: World, kind: ChargeKind) -> dict:
    return compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=kind,
    )


def test_the_free_days_are_priced_at_the_kinds_own_day(db: Database, world: World) -> None:
    ship(db, world)
    period = _period(db, world, ChargeKind.DEMURRAGE)
    payload = free_day_cost(db)
    assert payload["count"] == 1
    entry = payload["kinds"][0]
    assert entry["kind"] == "demurrage"
    assert entry["free_days"] == int(period["free_days"])
    assert entry["billable_days"] == int(period["billable_days"])
    assert entry["periods"] == 1
    assert int(entry["given_away_cents"]) >= 0
    assert payload["free_days"] == int(period["free_days"])


def test_the_share_counts_free_against_billed_days(db: Database, world: World) -> None:
    ship(db, world)
    period = _period(db, world, ChargeKind.DEMURRAGE)
    free = int(period["free_days"])
    billable = int(period["billable_days"])
    payload = free_day_cost(db)
    expected = round(100.0 * free / (free + billable), 1)
    assert payload["kinds"][0]["free_share"] == expected
