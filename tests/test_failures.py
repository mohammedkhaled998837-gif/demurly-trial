"""Failure paths across the store and the domain that the happy path never reaches."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain.admin import diagnose
from demurly.domain.bookings import open_booking
from demurly.domain.disputes import decide_dispute, open_dispute
from demurly.domain.invoices import create_invoice, invoice_view, void_invoice
from demurly.domain.moves import record_move
from demurly.domain.payments import record_payment
from demurly.domain.period_admin import compute_period
from demurly.domain.registry import (
    register_carrier,
    register_container,
    register_container_type,
    register_customer,
    register_location,
)
from demurly.domain.tariff_admin import register_tariff
from demurly.specs.enums import ChargeKind, DisputeStatus, LocationKind, MoveKind, PaymentMethod
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import organisation
from demurly.store.db import Database


def test_duplicate_location_is_refused(db: Database, world: World) -> None:
    with pytest.raises(DemurlyError) as caught:
        register_location(db, actor="setup", code=world.port, name="Again", kind=LocationKind.PORT)
    assert caught.value.code is ErrorCode.DUPLICATE


def test_bad_country_code_is_refused(db: Database) -> None:
    with pytest.raises(DemurlyError) as caught:
        register_location(
            db, actor="setup", code="NEWPORT", name="X", kind=LocationKind.PORT, country_code="EGY"
        )
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_duplicate_carrier_and_customer_are_refused(db: Database, world: World) -> None:
    with pytest.raises(DemurlyError):
        register_carrier(db, actor="setup", code=world.carrier, name="Again")
    with pytest.raises(DemurlyError):
        register_customer(db, actor="setup", code=world.customer, name="Again")


def test_bad_customer_terms_are_refused(db: Database) -> None:
    with pytest.raises(DemurlyError) as caught:
        register_customer(db, actor="setup", code="LATE", name="Late payer", payment_terms_days=400)
    assert caught.value.code is ErrorCode.INVALID_VALUE
    with pytest.raises(DemurlyError):
        register_customer(db, actor="setup", code="BADMAIL", name="Bad mail", billing_email="nope")


def test_duplicate_container_type_and_container_are_refused(db: Database, world: World) -> None:
    with pytest.raises(DemurlyError):
        register_container_type(
            db, actor="setup", code=world.type_code, name="Again", nominal_teu=2
        )
    with pytest.raises(DemurlyError):
        register_container(
            db,
            actor="setup",
            number=world.container,
            type_code=world.type_code,
            carrier_code=world.carrier,
        )


def test_duplicate_booking_and_tariff_are_refused(db: Database, world: World) -> None:
    with pytest.raises(DemurlyError):
        open_booking(
            db,
            actor="setup",
            code=world.booking,
            customer_code=world.customer,
            carrier_code=world.carrier,
            bl_number="BL-2",
            vessel="V",
            voyage="1",
            opened_on="2026-01-02",
        )
    with pytest.raises(DemurlyError):
        register_tariff(
            db,
            actor="setup",
            carrier_code=world.carrier,
            type_code=world.type_code,
            kind=ChargeKind.DEMURRAGE,
            free_days=5,
            day_basis="calendar",
            tiers=[{"from_day": 1, "to_day": None, "per_day_cents": 100}],
        )


def test_a_container_must_belong_to_the_booking_carrier(db: Database, world: World) -> None:
    register_carrier(db, actor="setup", code="CMDU", name="CMA CGM")
    other = open_booking(
        db,
        actor="setup",
        code="BKG-2",
        customer_code=world.customer,
        carrier_code="CMDU",
        bl_number="BL-9",
        vessel="V",
        voyage="9",
        opened_on="2026-01-02",
    )
    assert other["carrier_code"] == "CMDU"
    with pytest.raises(DemurlyError) as caught:
        record_move(
            db,
            actor="gate",
            container_number=world.container,
            booking_code="BKG-2",
            kind=MoveKind.DISCHARGE,
            location_code=world.port,
            occurred_on="2026-01-05",
        )
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_gate_in_needs_the_container_outside(db: Database, world: World) -> None:
    ship(db, world, empty_return=None)
    record_move(
        db,
        actor="gate",
        container_number=world.container,
        booking_code=world.booking,
        kind=MoveKind.GATE_IN,
        location_code=world.port,
        occurred_on="2026-01-14",
    )
    record_move(
        db,
        actor="gate",
        container_number=world.container,
        booking_code=world.booking,
        kind=MoveKind.EMPTY_RETURN,
        location_code=world.depot,
        occurred_on="2026-01-15",
    )
    with pytest.raises(DemurlyError) as caught:
        record_move(
            db,
            actor="gate",
            container_number=world.container,
            booking_code=world.booking,
            kind=MoveKind.GATE_IN,
            location_code=world.port,
            occurred_on="2026-01-16",
        )
    assert caught.value.code is ErrorCode.EVENT_ORDER


def test_a_waiver_larger_than_the_charge_is_refused(db: Database, world: World) -> None:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    dispute = open_dispute(
        db, actor="desk", period_id=int(period["id"]), opened_on="2026-01-21", reason="claim"
    )
    with pytest.raises(DemurlyError) as caught:
        decide_dispute(
            db,
            actor="supervisor",
            dispute_id=int(dispute["id"]),
            decision=DisputeStatus.UPHELD,
            decided_on="2026-01-22",
            waiver="99.00",
        )
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_a_decided_dispute_cannot_be_decided_again(db: Database, world: World) -> None:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    dispute = open_dispute(
        db, actor="desk", period_id=int(period["id"]), opened_on="2026-01-21", reason="claim"
    )
    decide_dispute(
        db,
        actor="supervisor",
        dispute_id=int(dispute["id"]),
        decision=DisputeStatus.REJECTED,
        decided_on="2026-01-22",
    )
    with pytest.raises(DemurlyError) as caught:
        decide_dispute(
            db,
            actor="supervisor",
            dispute_id=int(dispute["id"]),
            decision=DisputeStatus.UPHELD,
            decided_on="2026-01-23",
            waiver="1.00",
        )
    assert caught.value.code is ErrorCode.DISPUTE_STATE


def test_a_dispute_needs_a_closed_period(db: Database, world: World) -> None:
    ship(db, world, discharge="2026-01-05", gate_out="2026-01-07", empty_return="2026-01-08")
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    with pytest.raises(DemurlyError) as caught:
        open_dispute(
            db, actor="desk", period_id=int(period["id"]), opened_on="2026-01-21", reason="claim"
        )
    assert caught.value.code is ErrorCode.PERIOD_STATE


def test_voiding_a_paid_invoice_is_refused(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        amount="10.00",
        method=PaymentMethod.CASH,
        reference="TRX-3",
    )
    with pytest.raises(DemurlyError) as caught:
        void_invoice(db, actor="billing", number=invoice.invoice["number"], reason="wrong")
    assert caught.value.code is ErrorCode.INVOICE_STATE


def test_invoice_numbers_advance_and_carry_the_year(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    first = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    assert first.invoice["number"] == "INV-2026-00001"
    with pytest.raises(DemurlyError) as caught:
        create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-25")
    assert caught.value.code is ErrorCode.NOTHING_TO_INVOICE


def test_invoice_view_reports_the_balance(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    view = invoice_view(db, invoice.invoice["number"])
    assert view["outstanding_cents"] == 3000
    assert view["lines"][0]["quantity_days"] == 2


def test_doctor_reports_a_tampered_invoice(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    db.connection.execute("UPDATE invoices SET total_cents = total_cents + 1")
    report = diagnose(db)
    assert report["ok"] is False
    broken = [check["check"] for check in report["checks"] if not check["ok"]]
    assert "invoice arithmetic" in broken


def test_organisation_lists_reflect_the_seed(db: Database, world: World) -> None:
    conn = db.connection
    assert [row["code"] for row in organisation.list_carriers(conn)] == [world.carrier]
    assert [row["code"] for row in organisation.list_customers(conn)] == [world.customer]
    assert organisation.get_customer(conn, world.customer)["name"] == "Acme Trading"
    with pytest.raises(DemurlyError) as caught:
        organisation.get_customer(conn, "NOBODY")
    assert caught.value.code is ErrorCode.NOT_FOUND


def test_a_second_cycle_needs_a_new_booking(db: Database, world: World) -> None:
    ship(db, world)
    with pytest.raises(DemurlyError) as caught:
        record_move(
            db,
            actor="gate",
            container_number=world.container,
            booking_code=world.booking,
            kind=MoveKind.DISCHARGE,
            location_code=world.port,
            occurred_on="2026-02-01",
        )
    assert caught.value.code is ErrorCode.EVENT_ORDER
    assert "new booking" in caught.value.detail


def test_customer_terms_can_be_updated_and_are_audited(db: Database, world: World) -> None:
    from demurly.domain.registry import update_customer_terms

    updated = update_customer_terms(
        db,
        actor="credit",
        code=world.customer,
        payment_terms_days=45,
        discount_bp=1000,
        credit_limit_cents=500_000,
    )
    assert updated["payment_terms_days"] == 45
    assert updated["discount_bp"] == 1000
    assert updated["name"] == "Acme Trading"
    entry = db.connection.execute(
        "SELECT action, detail_json FROM audit_log WHERE action = 'customer.updated'"
    ).fetchone()
    assert entry is not None
    assert "payment_terms_days" in entry["detail_json"]
    deactivated = update_customer_terms(db, actor="credit", code=world.customer, active=False)
    assert deactivated["active"] == 0
