"""The days a stop took matter more than the count."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.stop_reasons import stop_reasons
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


def test_one_reason_that_took_most_of_the_days_leads(db: Database, world: World) -> None:
    _stop(db, world, start_on="2026-01-06", end_on="2026-01-08", reason="terminal closure")
    _stop(db, world, start_on="2026-01-09", end_on="2026-01-09", reason="customs hold")
    payload = stop_reasons(db)
    assert payload["count"] == 2
    assert payload["stops"] == 2
    assert payload["days"] == 4
    lead = payload["reasons"][0]
    assert lead["reason"] == "terminal closure"
    assert lead["days"] == 3
    assert lead["average_days"] == 3.0
    assert lead["share_of_days"] == 75.0


def test_the_same_reason_twice_is_one_line(db: Database, world: World) -> None:
    _stop(db, world, start_on="2026-01-06", end_on="2026-01-07", reason="terminal closure")
    _stop(db, world, start_on="2026-01-09", end_on="2026-01-10", reason="terminal closure")
    payload = stop_reasons(db)
    assert payload["count"] == 1
    assert payload["reasons"][0]["stops"] == 2
    assert payload["reasons"][0]["days"] == 4
    assert payload["reasons"][0]["average_days"] == 2.0
