"""A stopped day is a day the clock ran and the bill did not."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.period_admin import compute_period
from demurly.domain.stop_day_cost import stop_day_cost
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


def test_no_stops_means_no_money_lost(db: Database, world: World) -> None:
    _period(db, world)
    payload = stop_day_cost(db)
    assert payload["count"] == 1
    assert payload["stopped_days"] == 0
    assert payload["lost"] == "0.00"
    assert payload["kinds"][0]["lost_share"] == 0.0


def test_a_stopped_day_is_priced_at_the_kinds_own_rate(db: Database, world: World) -> None:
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
    payload = stop_day_cost(db)
    entry = payload["kinds"][0]
    billable = int(period["billable_days"])
    per_day = round(int(period["amount_cents"]) / billable) if billable else 0
    assert entry["stopped_days"] == 2
    assert entry["day_rate"] == format_money(per_day)
    assert int(entry["lost_cents"]) == per_day * 2
    assert payload["stopped_days"] == 2


def format_money(cents: int) -> str:
    from demurly.domain.money import format_cents

    return format_cents(cents)
