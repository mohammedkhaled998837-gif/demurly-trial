"""Stopped clocks: days the equipment was not the customer's to return."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain.clock import preview_period
from demurly.domain.period_admin import compute_period
from demurly.domain.stops import clock_stops, record_stop
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def _stop(db: Database, world: World, start_on: str, end_on: str) -> dict:
    return record_stop(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
        start_on=start_on,
        end_on=end_on,
        reason="terminal closed after the storm",
    )


def test_a_stop_takes_its_days_out_of_the_clock(db: Database, world: World) -> None:
    ship(db, world)
    before = preview_period(
        db,
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    _stop(db, world, "2026-01-08", "2026-01-09")
    after = preview_period(
        db,
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    assert after.elapsed_days == before.elapsed_days - 2
    assert after.amount_cents < before.amount_cents


def test_a_stop_recorded_before_the_clock_starts_is_clipped(db: Database, world: World) -> None:
    ship(db, world)
    _stop(db, world, "2025-12-20", "2026-01-06")
    pricing = preview_period(
        db,
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    assert pricing.elapsed_days == 7 - 1


def test_two_overlapping_stops_do_not_count_a_day_twice(db: Database, world: World) -> None:
    ship(db, world)
    _stop(db, world, "2026-01-07", "2026-01-09")
    _stop(db, world, "2026-01-08", "2026-01-10")
    pricing = preview_period(
        db,
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    assert pricing.elapsed_days == 7 - 4


def test_a_stop_cannot_end_before_it_starts(db: Database, world: World) -> None:
    ship(db, world)
    with pytest.raises(DemurlyError) as caught:
        _stop(db, world, "2026-01-09", "2026-01-08")
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_a_computed_period_prices_the_stopped_clock(db: Database, world: World) -> None:
    ship(db, world)
    _stop(db, world, "2026-01-08", "2026-01-09")
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    assert period["elapsed_days"] == 5


def test_the_stops_of_a_clock_can_be_listed(db: Database, world: World) -> None:
    ship(db, world)
    _stop(db, world, "2026-01-08", "2026-01-09")
    rows = clock_stops(
        db,
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    assert len(rows) == 1
    assert rows[0]["reason"] == "terminal closed after the storm"
    assert rows[0]["created_by"] == "desk"


def test_a_stop_on_one_charge_kind_leaves_the_other_alone(db: Database, world: World) -> None:
    ship(db, world)
    _stop(db, world, "2026-01-08", "2026-01-09")
    detention = preview_period(
        db,
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DETENTION,
    )
    assert detention.elapsed_days == 8
