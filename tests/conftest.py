"""A small but real shipping desk: one port, one carrier, one customer, one box."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from demurly.domain.bookings import open_booking
from demurly.domain.moves import record_move
from demurly.domain.registry import (
    register_carrier,
    register_container,
    register_container_type,
    register_customer,
    register_location,
)
from demurly.domain.tariff_admin import register_tariff
from demurly.specs.enums import ChargeKind, ContainerStatus, DayBasis, LocationKind, MoveKind
from demurly.store import equipment
from demurly.store.db import Database
from desk_day import desk_day as desk_day

VALID_CONTAINER = "CSQU3054383"

DEMURRAGE_TIERS: list[dict[str, Any]] = [
    {"from_day": 1, "to_day": 5, "per_day_cents": 1500},
    {"from_day": 6, "to_day": 10, "per_day_cents": 3000},
    {"from_day": 11, "to_day": None, "per_day_cents": 4500},
]

DETENTION_TIERS: list[dict[str, Any]] = [
    {"from_day": 1, "to_day": 4, "per_day_cents": 2000},
    {"from_day": 5, "to_day": None, "per_day_cents": 3500},
]


@pytest.fixture
def db(tmp_path: Path) -> Iterator[Database]:
    """A fresh ledger per test."""
    database = Database.create(tmp_path / "ledger.db")
    try:
        yield database
    finally:
        database.close()


@dataclass(frozen=True)
class World:
    """The identifiers a test needs to talk about the seeded desk."""

    port: str = "EGALY"
    depot: str = "EGALY-DEPOT"
    carrier: str = "MAEU"
    customer: str = "ACME"
    type_code: str = "40HC"
    container: str = VALID_CONTAINER
    booking: str = "BKG-1"


@pytest.fixture
def world(db: Database) -> World:
    """Seed places, a carrier, a customer, equipment, tariffs and a booking."""
    seeded = World()
    register_location(
        db,
        actor="setup",
        code=seeded.port,
        name="Alexandria",
        kind=LocationKind.PORT,
        country_code="EG",
    )
    register_location(
        db, actor="setup", code=seeded.depot, name="Alexandria depot", kind=LocationKind.DEPOT
    )
    register_carrier(db, actor="setup", code=seeded.carrier, name="Maersk Line")
    register_customer(db, actor="setup", code=seeded.customer, name="Acme Trading")
    register_container_type(
        db, actor="setup", code=seeded.type_code, name="40ft high cube", nominal_teu=2
    )
    register_container(
        db,
        actor="setup",
        number=seeded.container,
        type_code=seeded.type_code,
        carrier_code=seeded.carrier,
    )
    open_booking(
        db,
        actor="setup",
        code=seeded.booking,
        customer_code=seeded.customer,
        carrier_code=seeded.carrier,
        bl_number="BL-1001",
        vessel="Maersk Sealand",
        voyage="012W",
        opened_on="2026-01-01",
    )
    register_tariff(
        db,
        actor="setup",
        carrier_code=seeded.carrier,
        type_code=seeded.type_code,
        kind=ChargeKind.DEMURRAGE,
        free_days=5,
        day_basis=DayBasis.CALENDAR,
        tiers=DEMURRAGE_TIERS,
    )
    register_tariff(
        db,
        actor="setup",
        carrier_code=seeded.carrier,
        type_code=seeded.type_code,
        kind=ChargeKind.DETENTION,
        free_days=3,
        day_basis=DayBasis.CALENDAR,
        tiers=DETENTION_TIERS,
    )
    return seeded


def ship(
    db: Database,
    world: World,
    *,
    discharge: str | None = "2026-01-05",
    gate_out: str | None = "2026-01-12",
    empty_return: str | None = "2026-01-20",
    actor: str = "gatehouse",
) -> None:
    """Record the moves of one ordinary import cycle, skipping any the test omits."""
    if discharge is not None:
        record_move(
            db,
            actor=actor,
            container_number=world.container,
            booking_code=world.booking,
            kind=MoveKind.DISCHARGE,
            location_code=world.port,
            occurred_on=discharge,
        )
    if gate_out is not None:
        record_move(
            db,
            actor=actor,
            container_number=world.container,
            booking_code=world.booking,
            kind=MoveKind.GATE_OUT,
            location_code=world.port,
            occurred_on=gate_out,
        )
    if empty_return is not None:
        record_move(
            db,
            actor=actor,
            container_number=world.container,
            booking_code=world.booking,
            kind=MoveKind.EMPTY_RETURN,
            location_code=world.depot,
            occurred_on=empty_return,
        )


def container_status(db: Database, number: str = VALID_CONTAINER) -> str:
    """The stored status of a container."""
    return str(equipment.get_container(db.connection, number)["status"])


def assert_status(db: Database, expected: ContainerStatus, number: str = VALID_CONTAINER) -> None:
    """Assert the container sits in one state."""
    assert container_status(db, number) == expected.value
