"""A reason on one carrier's boxes is that carrier's process."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.stop_reason_by_carrier import stop_reason_by_carrier
from demurly.domain.stops import record_stop
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _stop(db: Database, world: World, *, start_on: str, end_on: str, reason: str) -> None:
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


def test_a_reason_lands_against_the_carrier(db: Database, world: World) -> None:
    ship(db, world)
    _stop(db, world, start_on="2026-01-06", end_on="2026-01-08", reason="terminal closure")
    payload = stop_reason_by_carrier(db)
    assert payload["count"] == 1
    assert payload["carriers"] == [world.carrier]
    entry = payload["pairs"][0]
    assert entry["carrier"] == world.carrier
    assert entry["reason"] == "terminal closure"
    assert entry["days"] == 3
    assert entry["share_of_days"] == 100.0


def test_two_reasons_are_two_lines(db: Database, world: World) -> None:
    ship(db, world)
    _stop(db, world, start_on="2026-01-06", end_on="2026-01-06", reason="terminal closure")
    _stop(db, world, start_on="2026-01-09", end_on="2026-01-10", reason="customs hold")
    payload = stop_reason_by_carrier(db)
    assert payload["count"] == 2
    assert payload["stops"] == 2
    assert payload["days"] == 3
    assert {row["reason"] for row in payload["pairs"]} == {"terminal closure", "customs hold"}
