"""Moves, the container cycle, and pricing a clock from a tariff."""

from __future__ import annotations

import pytest

from conftest import DEMURRAGE_TIERS, World, assert_status, ship
from demurly.domain.bookings import close_booking
from demurly.domain.clock import preview_period
from demurly.domain.moves import record_move
from demurly.domain.period_admin import compute_period
from demurly.domain.tariff_admin import revise_tariff
from demurly.specs.enums import (
    ChargeKind,
    ContainerStatus,
    DayBasis,
    MoveKind,
)
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def test_moves_walk_the_container_through_its_cycle(db: Database, world: World) -> None:
    record_move(
        db,
        actor="gatehouse",
        container_number=world.container,
        booking_code=world.booking,
        kind=MoveKind.DISCHARGE,
        location_code=world.port,
        occurred_on="2026-01-05",
    )
    assert_status(db, ContainerStatus.DISCHARGED)
    record_move(
        db,
        actor="gatehouse",
        container_number=world.container,
        booking_code=world.booking,
        kind=MoveKind.GATE_OUT,
        location_code=world.port,
        occurred_on="2026-01-12",
    )
    assert_status(db, ContainerStatus.GATED_OUT)
    record_move(
        db,
        actor="gatehouse",
        container_number=world.container,
        booking_code=world.booking,
        kind=MoveKind.EMPTY_RETURN,
        location_code=world.depot,
        occurred_on="2026-01-20",
    )
    assert_status(db, ContainerStatus.RETURNED)


def test_gate_out_before_discharge_is_refused(db: Database, world: World) -> None:
    with pytest.raises(DemurlyError) as caught:
        record_move(
            db,
            actor="gatehouse",
            container_number=world.container,
            booking_code=world.booking,
            kind=MoveKind.GATE_OUT,
            location_code=world.port,
            occurred_on="2026-01-05",
        )
    assert caught.value.code is ErrorCode.EVENT_ORDER


def test_a_move_may_not_precede_the_previous_one(db: Database, world: World) -> None:
    record_move(
        db,
        actor="gatehouse",
        container_number=world.container,
        booking_code=world.booking,
        kind=MoveKind.DISCHARGE,
        location_code=world.port,
        occurred_on="2026-01-05",
    )
    with pytest.raises(DemurlyError) as caught:
        record_move(
            db,
            actor="gatehouse",
            container_number=world.container,
            booking_code=world.booking,
            kind=MoveKind.GATE_OUT,
            location_code=world.port,
            occurred_on="2026-01-04",
        )
    assert caught.value.code is ErrorCode.EVENT_ORDER


def test_closed_bookings_take_no_moves(db: Database, world: World) -> None:
    ship(db, world)
    close_booking(db, actor="desk", code=world.booking, closed_on="2026-01-25")
    with pytest.raises(DemurlyError) as caught:
        record_move(
            db,
            actor="gatehouse",
            container_number=world.container,
            booking_code=world.booking,
            kind=MoveKind.GATE_OUT,
            location_code=world.port,
            occurred_on="2026-01-26",
        )
    assert caught.value.code is ErrorCode.BOOKING_CLOSED


def test_booking_close_is_blocked_while_a_clock_runs(db: Database, world: World) -> None:
    ship(db, world, empty_return=None)
    with pytest.raises(DemurlyError) as caught:
        close_booking(db, actor="desk", code=world.booking, closed_on="2026-01-25")
    assert caught.value.code is ErrorCode.CONTAINER_IN_USE


def test_demurrage_charges_only_days_beyond_free_time(db: Database, world: World) -> None:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    assert period["elapsed_days"] == 7
    assert period["free_days"] == 5
    assert period["billable_days"] == 2
    assert period["amount_cents"] == 3000
    assert period["status"] == "closed"


def test_detention_charges_days_outside_the_terminal(db: Database, world: World) -> None:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DETENTION,
    )
    assert period["elapsed_days"] == 8
    assert period["billable_days"] == 5
    assert period["amount_cents"] == 4 * 2000 + 1 * 3500


def test_a_running_clock_is_incomplete_not_free(db: Database, world: World) -> None:
    ship(db, world, empty_return=None)
    with pytest.raises(DemurlyError) as caught:
        compute_period(
            db,
            actor="desk",
            container_number=world.container,
            booking_code=world.booking,
            kind=ChargeKind.DETENTION,
        )
    assert caught.value.code is ErrorCode.PERIOD_INCOMPLETE


def test_the_same_clock_cannot_be_priced_twice(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    with pytest.raises(DemurlyError) as caught:
        compute_period(
            db,
            actor="desk",
            container_number=world.container,
            booking_code=world.booking,
            kind=ChargeKind.DEMURRAGE,
        )
    assert caught.value.code is ErrorCode.PERIOD_OVERLAP


def test_free_time_inside_the_window_produces_no_charge(db: Database, world: World) -> None:
    ship(db, world, discharge="2026-01-05", gate_out="2026-01-08", empty_return="2026-01-09")
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    assert period["billable_days"] == 0
    assert period["status"] == "no_charge"


def test_working_day_basis_skips_weekends_and_holidays(db: Database, world: World) -> None:
    from demurly.domain.calendar import register_holiday
    from demurly.store import organisation

    revise_tariff(
        db,
        actor="setup",
        carrier_code=world.carrier,
        type_code=world.type_code,
        kind=ChargeKind.DEMURRAGE,
        free_days=0,
        day_basis=DayBasis.WORKING,
        tiers=DEMURRAGE_TIERS,
        effective_on="2026-01-01",
    )
    port = organisation.get_location(db.connection, world.port)
    register_holiday(
        db.connection, location_id=int(port["id"]), day="2026-01-08", name="Coptic Christmas"
    )
    ship(db, world, discharge="2026-01-05", gate_out="2026-01-12", empty_return=None)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    assert period["elapsed_days"] == 4
    assert period["amount_cents"] == 4 * 1500


def test_a_missing_tariff_is_refused(db: Database, world: World) -> None:
    from demurly.domain.registry import register_container, register_container_type

    register_container_type(db, actor="setup", code="20GP", name="20ft general", nominal_teu=1)
    register_container(
        db, actor="setup", number="MSKU1234565", type_code="20GP", carrier_code=world.carrier
    )
    record_move(
        db,
        actor="gatehouse",
        container_number="MSKU1234565",
        booking_code=world.booking,
        kind=MoveKind.DISCHARGE,
        location_code=world.port,
        occurred_on="2026-01-05",
    )
    record_move(
        db,
        actor="gatehouse",
        container_number="MSKU1234565",
        booking_code=world.booking,
        kind=MoveKind.GATE_OUT,
        location_code=world.port,
        occurred_on="2026-01-09",
    )
    with pytest.raises(DemurlyError) as caught:
        compute_period(
            db,
            actor="desk",
            container_number="MSKU1234565",
            booking_code=world.booking,
            kind=ChargeKind.DEMURRAGE,
        )
    assert caught.value.code is ErrorCode.TARIFF_MISSING


def test_preview_prices_without_writing(db: Database, world: World) -> None:
    ship(db, world)
    pricing = preview_period(
        db, container_number=world.container, booking_code=world.booking, kind=ChargeKind.DEMURRAGE
    )
    assert pricing.billable_days == 2
    assert pricing.as_dict()["amount_cents"] == 3000
    assert db.connection.execute("SELECT count(*) AS n FROM charge_periods").fetchone()["n"] == 0
