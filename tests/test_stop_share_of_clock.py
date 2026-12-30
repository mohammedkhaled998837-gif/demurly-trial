"""A kind whose clock is stopped a fifth of the time is argued about, not billed."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.period_admin import compute_period
from demurly.domain.stop_share_of_clock import stop_share_of_clock
from demurly.domain.stops import record_stop
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _period(db: Database, world: World) -> dict:
    ship(db, world)
    return compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )


def test_a_stopped_day_comes_off_the_billed_days(db: Database, world: World) -> None:
    period = _period(db, world)
    record_stop(
        db,
        actor="gatehouse",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
        start_on="2026-01-06",
        end_on="2026-01-07",
        reason="terminal closure",
    )
    payload = stop_share_of_clock(db)
    assert payload["count"] == 1
    entry = payload["kinds"][0]
    assert entry["kind"] == "demurrage"
    assert entry["elapsed_days"] == int(period["elapsed_days"])
    assert entry["stopped_days"] == 2
    assert entry["stops"] == 1
    assert entry["billed_days"] == entry["elapsed_days"] - 2
    assert payload["stopped_share"] == round(200.0 / entry["elapsed_days"], 1)


def test_no_stops_means_no_share(db: Database, world: World) -> None:
    _period(db, world)
    payload = stop_share_of_clock(db)
    assert payload["stopped_days"] == 0
    assert payload["stopped_share"] == 0.0
    assert payload["kinds"][0]["billed_days"] == payload["kinds"][0]["elapsed_days"]
