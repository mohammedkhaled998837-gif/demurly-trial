"""Negotiated customer tariffs: agreed rates beat the published table."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain.clock import preview_period
from demurly.domain.negotiated import (
    register_customer_tariff,
    retire_customer_tariff,
    revise_customer_tariff,
)
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind, DayBasis
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database

CHEAP_TIERS = [{"from_day": 1, "to_day": None, "per_day_cents": 500}]


def _agree(db: Database, world: World, tiers: list[dict[str, object]] | None = None) -> dict:
    return register_customer_tariff(
        db,
        actor="pricing",
        customer_code=world.customer,
        type_code=world.type_code,
        kind=ChargeKind.DEMURRAGE,
        free_days=5,
        day_basis=DayBasis.CALENDAR,
        tiers=tiers or CHEAP_TIERS,
    )


def test_a_negotiated_rate_prices_the_booking_instead_of_the_published_table(
    db: Database, world: World
) -> None:
    ship(db, world)
    published = preview_period(
        db,
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    assert published.tariff_source == "carrier"
    _agree(db, world)
    negotiated = preview_period(
        db,
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    assert negotiated.tariff_source == "customer"
    assert negotiated.amount_cents < published.amount_cents
    assert negotiated.billable_days == published.billable_days


def test_a_computed_period_records_which_table_priced_it(db: Database, world: World) -> None:
    ship(db, world)
    agreed = _agree(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    assert period["customer_tariff_id"] == agreed["id"]
    assert period["amount_cents"] == 500 * period["billable_days"]


def test_retiring_the_agreement_returns_the_booking_to_the_published_table(
    db: Database, world: World
) -> None:
    ship(db, world)
    _agree(db, world)
    retired = retire_customer_tariff(
        db,
        actor="pricing",
        customer_code=world.customer,
        type_code=world.type_code,
        kind=ChargeKind.DEMURRAGE,
        effective_on="2026-01-01",
    )
    assert retired["active"] == 0
    pricing = preview_period(
        db,
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    assert pricing.tariff_source == "carrier"


def test_a_second_agreement_for_the_same_terms_is_refused(db: Database, world: World) -> None:
    _agree(db, world)
    with pytest.raises(DemurlyError) as caught:
        _agree(db, world)
    assert caught.value.code is ErrorCode.DUPLICATE


def test_renegotiating_replaces_the_terms_and_reinstates_them(db: Database, world: World) -> None:
    ship(db, world)
    _agree(db, world)
    retire_customer_tariff(
        db,
        actor="pricing",
        customer_code=world.customer,
        type_code=world.type_code,
        kind=ChargeKind.DEMURRAGE,
        effective_on="2026-01-01",
    )
    revised = revise_customer_tariff(
        db,
        actor="pricing",
        customer_code=world.customer,
        type_code=world.type_code,
        kind=ChargeKind.DEMURRAGE,
        free_days=7,
        day_basis=DayBasis.CALENDAR,
        tiers=[{"from_day": 1, "to_day": None, "per_day_cents": 900}],
        effective_on="2026-01-01",
    )
    assert revised["active"] == 1
    assert revised["free_days"] == 7
    pricing = preview_period(
        db,
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    assert pricing.free_days == 7


def test_renegotiating_without_an_agreement_is_refused(db: Database, world: World) -> None:
    with pytest.raises(DemurlyError) as caught:
        revise_customer_tariff(
            db,
            actor="pricing",
            customer_code=world.customer,
            type_code=world.type_code,
            kind=ChargeKind.DEMURRAGE,
            free_days=3,
            day_basis=DayBasis.CALENDAR,
            tiers=CHEAP_TIERS,
        )
    assert caught.value.code is ErrorCode.TARIFF_MISSING


def test_a_negotiated_table_still_needs_a_valid_tier_schedule(db: Database, world: World) -> None:
    with pytest.raises(DemurlyError) as caught:
        _agree(db, world, tiers=[{"from_day": 2, "to_day": None, "per_day_cents": 500}])
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_an_agreement_alone_cannot_price_a_clock_without_a_published_table(
    db: Database, world: World
) -> None:
    """A period records the published tariff, so an agreement cannot stand alone."""
    ship(db, world)
    _agree(db, world)
    with db.transaction() as conn:
        conn.execute("UPDATE tariffs SET active = 0")
    with pytest.raises(DemurlyError) as caught:
        preview_period(
            db,
            container_number=world.container,
            booking_code=world.booking,
            kind=ChargeKind.DEMURRAGE,
        )
    assert caught.value.code is ErrorCode.TARIFF_MISSING
