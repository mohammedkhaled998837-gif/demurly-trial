"""Claim windows: the deadline a demurrage claim has to be raised inside."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain import receivables
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.registry import register_customer, update_customer_terms
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def _closed_period(db: Database, world: World) -> dict:
    ship(db, world)
    return compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )


def test_a_window_inside_the_deadline_bills_normally(db: Database, world: World) -> None:
    _closed_period(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, claim_window_days=90)
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-02-01"
    )
    assert invoice.invoice["total_cents"] == 3000


def test_a_claim_past_the_window_is_refused(db: Database, world: World) -> None:
    _closed_period(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, claim_window_days=30)
    with pytest.raises(DemurlyError) as caught:
        create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-04-01")
    assert caught.value.code is ErrorCode.TIME_BARRED
    assert "30-day claim window" in caught.value.detail


def test_a_barred_claim_can_be_raised_with_a_reason(db: Database, world: World) -> None:
    _closed_period(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, claim_window_days=30)
    invoice = create_invoice(
        db,
        actor="billing",
        customer_code=world.customer,
        issued_on="2026-04-01",
        accept_time_barred=True,
        time_bar_reason="the carrier granted an extension in writing",
    )
    assert invoice.invoice["total_cents"] == 3000


def test_a_barred_claim_raised_anyway_needs_a_reason(db: Database, world: World) -> None:
    _closed_period(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, claim_window_days=30)
    with pytest.raises(DemurlyError) as caught:
        create_invoice(
            db,
            actor="billing",
            customer_code=world.customer,
            issued_on="2026-04-01",
            accept_time_barred=True,
        )
    assert caught.value.code is ErrorCode.MISSING_FIELD


def test_a_customer_without_a_window_is_never_barred(db: Database, world: World) -> None:
    _closed_period(db, world)
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2027-01-01"
    )
    assert invoice.invoice["total_cents"] == 3000


def test_the_report_shows_the_days_left_and_the_barred_ones(db: Database, world: World) -> None:
    _closed_period(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, claim_window_days=30)
    open_payload = receivables.time_bar(db, as_of="2026-02-01")
    assert open_payload["barred"] == []
    assert open_payload["open"][0]["days_left"] == 10
    barred_payload = receivables.time_bar(db, as_of="2026-03-01")
    assert [item["period_id"] for item in barred_payload["barred"]] == [
        int(open_payload["open"][0]["period_id"])
    ]
    assert barred_payload["open"] == []


def test_the_report_keeps_unlimited_customers_apart(db: Database, world: World) -> None:
    _closed_period(db, world)
    register_customer(db, actor="setup", code="NOLIMIT", name="No Limit Trading")
    payload = receivables.time_bar(db, as_of="2027-01-01")
    assert payload["barred"] == []
    assert payload["open"][0]["days_left"] is None
