"""A stop is a judgement about who carries the day."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.stop_by_actor import stop_by_actor
from demurly.domain.stops import record_stop
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _stop(db: Database, world: World, *, actor: str, start_on: str, end_on: str) -> None:
    record_stop(
        db,
        actor=actor,
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
        start_on=start_on,
        end_on=end_on,
        reason="terminal closure",
    )


def test_the_person_who_took_the_days_leads(db: Database, world: World) -> None:
    ship(db, world)
    _stop(db, world, actor="gatehouse", start_on="2026-01-06", end_on="2026-01-08")
    payload = stop_by_actor(db)
    assert payload["count"] == 1
    assert payload["stops"] == 1
    assert payload["days"] == 3
    entry = payload["actors"][0]
    assert entry["actor"] == "gatehouse"
    assert entry["average_days"] == 3.0
    assert entry["share_of_days"] == 100.0


def test_two_people_split_the_days(db: Database, world: World) -> None:
    ship(db, world)
    _stop(db, world, actor="gatehouse", start_on="2026-01-06", end_on="2026-01-06")
    _stop(db, world, actor="supervisor", start_on="2026-01-09", end_on="2026-01-11")
    payload = stop_by_actor(db)
    assert payload["count"] == 2
    assert payload["days"] == 4
    assert payload["actors"][0]["actor"] == "supervisor"
