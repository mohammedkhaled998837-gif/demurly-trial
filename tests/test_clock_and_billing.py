"""Moves, clocks, disputes and invoices over one ordinary import cycle."""

from __future__ import annotations

import pytest

from conftest import DETENTION_TIERS, World, ship
from demurly.domain.bookings import close_booking
from demurly.domain.clock import preview_period
from demurly.domain.disputes import decide_dispute, open_dispute
from demurly.domain.invoices import create_invoice, void_invoice
from demurly.domain.money import format_cents
from demurly.domain.payments import record_payment
from demurly.domain.period_adjust import void_period
from demurly.domain.period_admin import compute_period
from demurly.domain.tariff_admin import revise_tariff
from demurly.specs.enums import (
    ChargeKind,
    DayBasis,
    DisputeStatus,
    PaymentMethod,
)
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import periods
from demurly.store.db import Database


def test_a_dispute_freezes_the_period_and_a_waiver_shrinks_the_line(
    db: Database, world: World
) -> None:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    dispute = open_dispute(
        db,
        actor="desk",
        period_id=int(period["id"]),
        opened_on="2026-01-21",
        reason="carrier delay in releasing the delivery order",
    )
    assert periods.get_period(db.connection, int(period["id"]))["status"] == "disputed"
    decided = decide_dispute(
        db,
        actor="supervisor",
        dispute_id=int(dispute["id"]),
        decision=DisputeStatus.UPHELD,
        decided_on="2026-01-23",
        waiver="10.00",
        note="half the demurrage refunded",
    )
    assert decided["status"] == "upheld"
    assert periods.get_period(db.connection, int(period["id"]))["status"] == "closed"
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    assert invoice.invoice["subtotal_cents"] == 2000
    assert "waiver 10.00" in invoice.lines[0]["description"]


def test_the_opener_cannot_decide_their_own_dispute(db: Database, world: World) -> None:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    dispute = open_dispute(
        db, actor="desk", period_id=int(period["id"]), opened_on="2026-01-21", reason="late release"
    )
    with pytest.raises(DemurlyError) as caught:
        decide_dispute(
            db,
            actor="desk",
            dispute_id=int(dispute["id"]),
            decision=DisputeStatus.UPHELD,
            decided_on="2026-01-22",
            waiver="1.00",
        )
    assert caught.value.code is ErrorCode.DISPUTE_STATE


def test_a_full_waiver_never_reaches_an_invoice(db: Database, world: World) -> None:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    dispute = open_dispute(
        db,
        actor="desk",
        period_id=int(period["id"]),
        opened_on="2026-01-21",
        reason="wrong free time",
    )
    decide_dispute(
        db,
        actor="supervisor",
        dispute_id=int(dispute["id"]),
        decision=DisputeStatus.UPHELD,
        decided_on="2026-01-22",
        waiver="30.00",
    )
    assert periods.get_period(db.connection, int(period["id"]))["status"] == "waived"
    with pytest.raises(DemurlyError) as caught:
        create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    assert caught.value.code is ErrorCode.NOTHING_TO_INVOICE


def test_a_rejected_dispute_restores_the_full_charge(db: Database, world: World) -> None:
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
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    assert invoice.invoice["subtotal_cents"] == 3000


def test_invoice_numbers_are_sequential_and_due_dates_follow_terms(
    db: Database, world: World
) -> None:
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
    assert first.invoice["due_on"] == "2026-02-23"


def test_payments_allocate_oldest_due_first_and_close_invoices(db: Database, world: World) -> None:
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
    payment = record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        amount="30.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TRX-1",
    )
    assert payment["allocations"][0]["invoice"] == invoice.invoice["number"]
    assert payment["unallocated_cents"] == 0
    stored = db.connection.execute(
        "SELECT status FROM invoices WHERE number = ?", (invoice.invoice["number"],)
    ).fetchone()
    assert stored["status"] == "paid"


def test_overpayment_is_refused(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    with pytest.raises(DemurlyError) as caught:
        record_payment(
            db,
            actor="cashier",
            customer_code=world.customer,
            received_on="2026-02-01",
            amount="31.00",
            method=PaymentMethod.CARD,
            reference="TRX-2",
        )
    assert caught.value.code is ErrorCode.INVOICE_OVERPAID


def test_voiding_an_invoice_returns_periods_to_closed(db: Database, world: World) -> None:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    void_invoice(
        db, actor="billing", number=invoice.invoice["number"], reason="issued to wrong entity"
    )
    assert periods.get_period(db.connection, int(period["id"]))["status"] == "closed"
    rebuilt = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-25"
    )
    assert rebuilt.invoice["subtotal_cents"] == 3000


def test_credit_limit_blocks_an_invoice_that_would_exceed_it(db: Database, world: World) -> None:
    from demurly.store import organisation

    customer = organisation.get_customer(db.connection, world.customer)
    db.connection.execute(
        "UPDATE customers SET credit_limit_cents = 1000 WHERE id = ?", (int(customer["id"]),)
    )
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    with pytest.raises(DemurlyError) as caught:
        create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    assert caught.value.code is ErrorCode.CREDIT_LIMIT_EXCEEDED


def test_amounts_are_reported_in_cents_on_the_wire(db: Database, world: World) -> None:
    ship(db, world)
    pricing = preview_period(
        db, container_number=world.container, booking_code=world.booking, kind=ChargeKind.DEMURRAGE
    )
    assert format_cents(pricing.amount_cents) == "30.00"
    assert DETENTION_TIERS[0]["per_day_cents"] == 2000


def test_a_period_can_be_voided_before_it_is_invoiced(db: Database, world: World) -> None:

    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    voided = void_period(
        db, actor="desk", period_id=int(period["id"]), reason="wrong gate-out date"
    )
    assert voided["status"] == "void"
    with pytest.raises(DemurlyError) as caught:
        void_period(db, actor="desk", period_id=int(period["id"]), reason="again")
    assert caught.value.code is ErrorCode.PERIOD_STATE


def test_an_invoiced_period_cannot_be_voided(db: Database, world: World) -> None:

    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    with pytest.raises(DemurlyError) as caught:
        void_period(db, actor="desk", period_id=int(period["id"]), reason="too late")
    assert caught.value.code is ErrorCode.PERIOD_STATE


def test_container_retirement_needs_a_closed_clock(db: Database, world: World) -> None:
    from demurly.domain.bookings import retire_container

    ship(db, world, empty_return=None)
    with pytest.raises(DemurlyError) as caught:
        retire_container(db, actor="desk", number=world.container, reason="sold")
    assert caught.value.code is ErrorCode.CONTAINER_IN_USE
    ship(db, world, discharge=None, gate_out=None, empty_return="2026-01-20")
    retired = retire_container(db, actor="desk", number=world.container, reason="sold")
    assert retired["status"] == "retired"
    with pytest.raises(DemurlyError) as caught:
        retire_container(db, actor="desk", number=world.container, reason="again")
    assert caught.value.code is ErrorCode.TRANSITION_BLOCKED


def test_compute_booking_prices_both_clocks_and_reports_skips(db: Database, world: World) -> None:
    from demurly.domain.clock_admin import compute_booking

    ship(db, world, empty_return=None)
    first = compute_booking(db, actor="desk", booking_code=world.booking)
    assert first["ok"] is False
    assert [item["kind"] for item in first["computed"]] == ["demurrage"]
    assert first["skipped"][0]["code"] == "DEMU-2003"
    ship(db, world, discharge=None, gate_out=None, empty_return="2026-01-20")
    second = compute_booking(db, actor="desk", booking_code=world.booking)
    assert second["ok"] is False
    assert [item["kind"] for item in second["skipped"]] == ["demurrage"]
    assert second["computed"][0]["kind"] == "detention"


def test_invoice_preview_writes_nothing_and_matches_the_invoice(db: Database, world: World) -> None:
    from demurly.domain.invoices import preview_invoice

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    preview = preview_invoice(db, customer_code=world.customer, issued_on="2026-01-24")
    assert preview.total_cents == 3000
    assert preview.due_on == "2026-02-23"
    assert db.connection.execute("SELECT count(*) AS n FROM invoices").fetchone()["n"] == 0
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    assert invoice.invoice["total_cents"] == preview.total_cents


def test_preview_reports_nothing_to_invoice(db: Database, world: World) -> None:
    from demurly.domain.invoices import preview_invoice

    with pytest.raises(DemurlyError) as caught:
        preview_invoice(db, customer_code=world.customer, issued_on="2026-01-24")
    assert caught.value.code is ErrorCode.NOTHING_TO_INVOICE


def test_an_invoice_can_bill_a_chosen_period(db: Database, world: World) -> None:
    ship(db, world)
    demurrage = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    detention = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DETENTION,
    )
    invoice = create_invoice(
        db,
        actor="billing",
        customer_code=world.customer,
        issued_on="2026-01-24",
        period_ids=(int(demurrage["id"]),),
    )
    assert len(invoice.lines) == 1
    assert invoice.invoice["subtotal_cents"] == 3000
    assert periods.get_period(db.connection, int(detention["id"]))["status"] == "closed"


def test_billing_a_period_that_is_not_open_is_refused(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    with pytest.raises(DemurlyError) as caught:
        create_invoice(
            db,
            actor="billing",
            customer_code=world.customer,
            issued_on="2026-01-24",
            period_ids=(99,),
        )
    assert caught.value.code is ErrorCode.NOT_FOUND


def test_negotiated_free_days_extend_the_clock(db: Database, world: World) -> None:
    from demurly.domain.bookings import adjust_free_days

    ship(db, world)
    adjust_free_days(
        db,
        actor="desk",
        code=world.booking,
        kind=ChargeKind.DEMURRAGE,
        days=2,
        reason="carrier delay",
    )
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    assert period["free_days"] == 7
    assert period["billable_days"] == 0
    assert period["status"] == "no_charge"


def test_negative_free_days_are_applied_and_clamped_at_zero(db: Database, world: World) -> None:
    from demurly.domain.bookings import adjust_free_days

    ship(db, world)
    adjust_free_days(
        db,
        actor="desk",
        code=world.booking,
        kind=ChargeKind.DEMURRAGE,
        days=-10,
        reason="contract renegotiation",
    )
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    assert period["free_days"] == 0
    assert period["billable_days"] == 7


def test_free_days_cannot_change_on_a_closed_booking(db: Database, world: World) -> None:
    from demurly.domain.bookings import adjust_free_days

    ship(db, world)
    close_booking(db, actor="desk", code=world.booking, closed_on="2026-01-25")
    with pytest.raises(DemurlyError) as caught:
        adjust_free_days(
            db, actor="desk", code=world.booking, kind=ChargeKind.DEMURRAGE, days=1, reason="late"
        )
    assert caught.value.code is ErrorCode.BOOKING_CLOSED


def test_a_zero_day_adjustment_is_refused(db: Database, world: World) -> None:
    from demurly.domain.bookings import adjust_free_days

    with pytest.raises(DemurlyError) as caught:
        adjust_free_days(
            db,
            actor="desk",
            code=world.booking,
            kind=ChargeKind.DEMURRAGE,
            days=0,
            reason="nothing",
        )
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_a_payment_can_target_one_invoice_first(db: Database, world: World) -> None:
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
    payment = record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        amount="10.00",
        method=PaymentMethod.CARD,
        reference="TRX-7",
        invoice_number=invoice.invoice["number"],
    )
    assert payment["allocations"] == [{"invoice": invoice.invoice["number"], "amount_cents": 1000}]
    assert payment["unallocated_cents"] == 0
    stored = db.connection.execute(
        "SELECT status FROM invoices WHERE number = ?", (invoice.invoice["number"],)
    ).fetchone()
    assert stored["status"] == "partially_paid"


def test_targeting_an_invoice_of_another_customer_is_refused(db: Database, world: World) -> None:
    from demurly.domain.registry import register_customer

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
    register_customer(db, actor="setup", code="OTHER", name="Other Trading")
    with pytest.raises(DemurlyError) as caught:
        record_payment(
            db,
            actor="cashier",
            customer_code="OTHER",
            received_on="2026-02-01",
            amount="5.00",
            method=PaymentMethod.CASH,
            reference="TRX-8",
            invoice_number=invoice.invoice["number"],
        )
    assert caught.value.code in {ErrorCode.INVALID_VALUE, ErrorCode.INVOICE_OVERPAID}


def test_period_view_explains_the_price(db: Database, world: World) -> None:
    from demurly.domain.clock_admin import period_view

    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    view = period_view(db, int(period["id"]))
    assert view["period"]["amount_cents"] == 3000
    assert view["tariff"]["free_days"] == 5
    assert view["tariff"]["tiers"][0]["per_day_cents"] == 1500
    assert view["disputes"] == []


def test_a_credit_note_reduces_what_an_invoice_owes(db: Database, world: World) -> None:
    from demurly.domain.invoice_adjustments import credit_invoice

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
    view = credit_invoice(
        db,
        actor="billing",
        number=invoice.invoice["number"],
        issued_on="2026-01-30",
        amount="10.00",
        reason="goodwill for the delay",
    )
    assert view["credited_cents"] == 1000
    assert view["outstanding_cents"] == 2000
    assert view["invoice"]["status"] == "partially_paid"


def test_a_full_credit_note_settles_the_invoice(db: Database, world: World) -> None:
    from demurly.domain.invoice_adjustments import credit_invoice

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
    view = credit_invoice(
        db,
        actor="billing",
        number=invoice.invoice["number"],
        issued_on="2026-01-30",
        amount="30.00",
        reason="billed in error",
    )
    assert view["invoice"]["status"] == "credited"
    assert view["outstanding_cents"] == 0


def test_a_credit_note_cannot_exceed_the_open_balance(db: Database, world: World) -> None:
    from demurly.domain.invoice_adjustments import credit_invoice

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
        amount="20.00",
        method=PaymentMethod.CASH,
        reference="R-3",
    )
    with pytest.raises(DemurlyError) as caught:
        credit_invoice(
            db,
            actor="billing",
            number=invoice.invoice["number"],
            issued_on="2026-02-02",
            amount="11.00",
            reason="too much",
        )
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_repricing_reprices_a_period_after_the_tariff_changed(db: Database, world: World) -> None:
    from demurly.domain.clock_admin import reprice_period

    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    before = int(period["amount_cents"])
    revise_tariff(
        db,
        actor="pricing",
        carrier_code=world.carrier,
        type_code=world.type_code,
        kind=ChargeKind.DEMURRAGE,
        free_days=0,
        day_basis=DayBasis.CALENDAR,
        tiers=[{"from_day": 1, "to_day": None, "per_day_cents": 999}],
        effective_on="2026-01-01",
    )
    view = reprice_period(db, actor="desk", period_id=int(period["id"]))
    assert int(view["period"]["amount_cents"]) == 999 * int(view["period"]["billable_days"])
    assert int(view["period"]["amount_cents"]) != before


def test_repricing_refuses_a_period_already_on_an_invoice(db: Database, world: World) -> None:
    from demurly.domain.clock_admin import reprice_period

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    with pytest.raises(DemurlyError) as caught:
        reprice_period(db, actor="desk", period_id=1)
    assert caught.value.code is ErrorCode.PERIOD_STATE


def test_repricing_refuses_a_period_under_an_open_dispute(db: Database, world: World) -> None:
    from demurly.domain.clock_admin import reprice_period

    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    open_dispute(
        db,
        actor="desk",
        period_id=int(period["id"]),
        opened_on="2026-01-25",
        reason="the gate-out time is wrong",
    )
    with pytest.raises(DemurlyError) as caught:
        reprice_period(db, actor="desk", period_id=int(period["id"]))
    assert caught.value.code is ErrorCode.OPEN_DISPUTE


def test_repricing_refuses_a_void_period(db: Database, world: World) -> None:
    from demurly.domain.clock_admin import reprice_period

    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    void_period(db, actor="desk", period_id=int(period["id"]), reason="entered twice")
    with pytest.raises(DemurlyError) as caught:
        reprice_period(db, actor="desk", period_id=int(period["id"]))
    assert caught.value.code is ErrorCode.PERIOD_STATE
