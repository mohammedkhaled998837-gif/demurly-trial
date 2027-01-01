"""Billing the interest a late payer has accrued: its own invoice, one line each."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain.interest_billing import charge_interest
from demurly.domain.invoices import create_invoice, invoice_view, void_invoice
from demurly.domain.money import format_cents
from demurly.domain.period_admin import compute_period
from demurly.domain.registry import register_customer, update_customer_terms
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import billing
from demurly.store.db import Database


def _overdue_invoice(db: Database, world: World) -> dict:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    return create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    ).invoice


def _thirty_days_late(invoice: dict) -> str:
    from demurly.domain.dates import add_days, format_date, parse_date

    return format_date(add_days(parse_date(invoice["due_on"], field="due_on"), 30))


def test_the_interest_becomes_an_invoice_of_its_own(db: Database, world: World) -> None:
    invoice = _overdue_invoice(db, world)
    result = charge_interest(
        db, actor="billing", as_of=_thirty_days_late(invoice), annual_rate_bp=1800
    )
    assert len(result["invoices"]) == 1
    raised = result["invoices"][0]
    assert raised["customer"] == world.customer
    assert raised["invoices"] == 1
    assert raised["interest"] == "0.44"
    assert result["total_interest"] == "0.44"
    view = invoice_view(db, raised["number"])
    assert view["invoice"]["kind"] == "interest"
    assert view["invoice"]["total_cents"] == 44
    assert view["lines"][0]["period_id"] is None
    assert "Interest on INV-2026-00001" in view["lines"][0]["description"]


def test_interest_is_exempt_even_for_a_taxable_customer(db: Database, world: World) -> None:
    invoice = _overdue_invoice(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, vat_bp=1400)
    result = charge_interest(
        db, actor="billing", as_of=_thirty_days_late(invoice), annual_rate_bp=1800
    )
    raised = result["invoices"][0]
    assert raised["interest"] == "0.44"
    assert raised["vat"] == "0.00"
    assert raised["total"] == "0.44"


def test_a_second_run_on_the_same_day_is_refused(db: Database, world: World) -> None:
    invoice = _overdue_invoice(db, world)
    day = _thirty_days_late(invoice)
    charge_interest(db, actor="billing", as_of=day, annual_rate_bp=1800)
    with pytest.raises(DemurlyError) as caught:
        charge_interest(db, actor="billing", as_of=day, annual_rate_bp=1800)
    assert caught.value.code is ErrorCode.DUPLICATE


def test_a_voided_interest_invoice_can_be_raised_again(db: Database, world: World) -> None:
    invoice = _overdue_invoice(db, world)
    day = _thirty_days_late(invoice)
    first = charge_interest(db, actor="billing", as_of=day, annual_rate_bp=1800)
    void_invoice(
        db,
        actor="billing",
        number=first["invoices"][0]["number"],
        reason="wrong rate",
    )
    again = charge_interest(db, actor="billing", as_of=day, annual_rate_bp=1800)
    assert again["invoices"][0]["number"] != first["invoices"][0]["number"]


def test_a_customer_with_nothing_overdue_is_refused_when_named(db: Database, world: World) -> None:
    register_customer(db, actor="credit", code="NILE", name="Nile Logistics")
    with pytest.raises(DemurlyError) as caught:
        charge_interest(
            db, actor="billing", as_of="2026-02-23", annual_rate_bp=1800, customer_code="NILE"
        )
    assert caught.value.code is ErrorCode.NOTHING_TO_INVOICE


def test_only_the_named_customer_is_billed(db: Database, world: World) -> None:
    invoice = _overdue_invoice(db, world)
    register_customer(db, actor="credit", code="NILE", name="Nile Logistics")
    result = charge_interest(
        db,
        actor="billing",
        as_of=_thirty_days_late(invoice),
        annual_rate_bp=1800,
        customer_code=world.customer,
    )
    assert [item["customer"] for item in result["invoices"]] == [world.customer]
    assert billing.list_invoices(db.connection)[0]["kind"] == "interest"


def test_the_daily_kind_keeps_interest_out_of_the_charges_register(
    db: Database, world: World
) -> None:
    invoice = _overdue_invoice(db, world)
    charge_interest(db, actor="billing", as_of=_thirty_days_late(invoice), annual_rate_bp=1800)
    kinds = {row["kind"] for row in billing.list_invoices(db.connection)}
    assert kinds == {"charges", "interest"}
    assert format_cents(44) == "0.44"


def test_the_register_and_the_list_separate_interest_from_charges(
    db: Database, world: World, tmp_path
) -> None:
    import csv as csv_module

    from demurly.domain.csv_export import export_invoices

    invoice = _overdue_invoice(db, world)
    charge_interest(db, actor="billing", as_of=_thirty_days_late(invoice), annual_rate_bp=1800)
    interest = billing.list_invoices(db.connection, kind="interest")
    charges = billing.list_invoices(db.connection, kind="charges")
    assert [row["number"] for row in interest] == [interest[0]["number"]]
    assert [row["number"] for row in charges] == [invoice["number"]]
    path = tmp_path / "invoices.csv"
    export_invoices(db, path=path)
    with path.open(newline="", encoding="utf-8") as handle:
        kinds = sorted(row["kind"] for row in csv_module.DictReader(handle))
    assert kinds == ["charges", "interest"]


def test_an_interest_invoice_does_not_earn_interest_of_its_own(db: Database, world: World) -> None:
    from demurly.domain.interest import late_interest

    invoice = _overdue_invoice(db, world)
    day = _thirty_days_late(invoice)
    raised = charge_interest(db, actor="billing", as_of=day, annual_rate_bp=1800)
    later = "2026-06-30"
    payload = late_interest(db, as_of=later, annual_rate_bp=1800)
    numbers = [row["number"] for row in payload["invoices"]]
    assert raised["invoices"][0]["number"] not in numbers
    assert numbers == [invoice["number"]]


def test_a_month_end_run_bills_charges_and_interest_in_one_pass(db: Database, world: World) -> None:
    from demurly.domain.invoice_run import invoice_run

    invoice = _overdue_invoice(db, world)
    payload = invoice_run(
        db,
        actor="billing",
        issued_on=_thirty_days_late(invoice),
        interest_rate_bp=1800,
    )
    assert payload["interest"]["total_interest"] == "0.44"
    assert len(payload["interest"]["invoices"]) == 1
    kinds = {row["kind"] for row in billing.list_invoices(db.connection)}
    assert kinds == {"charges", "interest"}


def test_a_run_without_a_rate_bills_no_interest(db: Database, world: World) -> None:
    from demurly.domain.invoice_run import invoice_run

    invoice = _overdue_invoice(db, world)
    payload = invoice_run(db, actor="billing", issued_on=_thirty_days_late(invoice))
    assert "interest" not in payload
    assert {row["kind"] for row in billing.list_invoices(db.connection)} == {"charges"}


def test_a_second_run_charges_only_what_accrued_since_the_last(db: Database, world: World) -> None:
    from demurly.domain.dates import add_days, format_date, parse_date

    invoice = _overdue_invoice(db, world)
    due = parse_date(invoice["due_on"], field="due_on")
    first = charge_interest(
        db, actor="billing", as_of=format_date(add_days(due, 30)), annual_rate_bp=1800
    )
    assert first["invoices"][0]["interest"] == "0.44"
    second = charge_interest(
        db, actor="billing", as_of=format_date(add_days(due, 60)), annual_rate_bp=1800
    )
    assert second["invoices"][0]["interest"] == "0.45"
    total = sum(
        int(row["subtotal_cents"]) for row in billing.list_invoices(db.connection, kind="interest")
    )
    assert total == 89


def test_the_customers_own_rate_bills_without_a_flag(db: Database, world: World) -> None:
    invoice = _overdue_invoice(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, interest_bp=1800)
    result = charge_interest(db, actor="billing", as_of=_thirty_days_late(invoice))
    assert result["rate"] == "per contract"
    assert result["invoices"][0]["interest"] == "0.44"


def test_a_customer_with_no_agreed_rate_is_skipped(db: Database, world: World) -> None:
    invoice = _overdue_invoice(db, world)
    register_customer(db, actor="credit", code="NILE", name="Nile Logistics", interest_bp=0)
    result = charge_interest(
        db, actor="billing", as_of=_thirty_days_late(invoice), annual_rate_bp=1800
    )
    assert [item["customer"] for item in result["invoices"]] == [world.customer]


def test_a_flag_overrides_the_agreed_rate(db: Database, world: World) -> None:
    invoice = _overdue_invoice(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, interest_bp=1000)
    result = charge_interest(
        db, actor="billing", as_of=_thirty_days_late(invoice), annual_rate_bp=1800
    )
    assert result["rate"] == "18.00%"
    assert result["invoices"][0]["interest"] == "0.44"


def test_a_book_with_no_rates_refuses_rather_than_guessing(db: Database, world: World) -> None:
    invoice = _overdue_invoice(db, world)
    with pytest.raises(DemurlyError) as caught:
        charge_interest(db, actor="billing", as_of=_thirty_days_late(invoice))
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_a_run_with_the_interest_flag_uses_each_contracts_rate(db: Database, world: World) -> None:
    from demurly.domain.invoice_run import invoice_run

    invoice = _overdue_invoice(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, interest_bp=1800)
    payload = invoice_run(
        db, actor="billing", issued_on=_thirty_days_late(invoice), bill_interest=True
    )
    assert payload["interest"]["total_interest"] == "0.44"
    assert payload["interest"]["rate"] == "per contract"


def test_a_run_with_the_flag_and_no_contract_rate_refuses(db: Database, world: World) -> None:
    from demurly.domain.invoice_run import invoice_run

    invoice = _overdue_invoice(db, world)
    with pytest.raises(DemurlyError) as caught:
        invoice_run(db, actor="billing", issued_on=_thirty_days_late(invoice), bill_interest=True)
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_a_customer_without_a_rate_is_skipped_when_another_has_one(
    db: Database, world: World
) -> None:
    invoice = _overdue_invoice(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, interest_bp=1800)
    register_customer(db, actor="credit", code="NILE", name="Nile Logistics", interest_bp=0)
    result = charge_interest(db, actor="billing", as_of=_thirty_days_late(invoice))
    assert [item["customer"] for item in result["invoices"]] == [world.customer]


def test_interest_that_rounds_to_nothing_is_refused_rather_than_invoiced(
    db: Database, world: World
) -> None:
    from demurly.domain.invoice_adjustments import credit_invoice

    invoice = _overdue_invoice(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, interest_bp=1800)
    credit_invoice(
        db,
        actor="billing",
        number=invoice["number"],
        issued_on="2026-01-30",
        amount="29.00",
        reason="almost all of it was wrong",
    )
    from demurly.domain.dates import add_days, format_date, parse_date

    due = parse_date(invoice["due_on"], field="due_on")
    with pytest.raises(DemurlyError) as caught:
        charge_interest(db, actor="billing", as_of=format_date(add_days(due, 1)))
    assert caught.value.code is ErrorCode.NOTHING_TO_INVOICE
