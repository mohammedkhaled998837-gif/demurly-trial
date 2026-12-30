"""Interest: what it charges, which invoice it lands on, and what it ignores."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain.interest import late_interest
from demurly.domain.interest_billing import charge_interest, preview_interest
from demurly.domain.invoices import create_invoice
from demurly.domain.money import cents_of
from demurly.domain.payments import record_payment
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind, PaymentMethod
from demurly.store import billing, invoice_balances, organisation
from demurly.store.db import Database
from money_helpers import bill, interest_billed, invoice


def test_interest_billed_for_one_invoice_is_not_taken_off_another(
    db: Database, world: World
) -> None:
    """Paying the older invoice must not wipe the interest accrued on the newer one."""
    invoice(db, world, number="INV-OLD", total="100.00", due_on="2026-01-10")
    invoice(db, world, number="INV-NEW", total="200.00", due_on="2026-01-20")

    first = charge_interest(db, actor="desk", as_of="2026-03-01", annual_rate_bp=3650)
    assert first["invoices"][0]["interest_cents"] > 0

    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-03-05",
        amount="100.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TR-OLD",
        invoice_number="INV-OLD",
    )

    second = charge_interest(db, actor="desk", as_of="2026-03-15", annual_rate_bp=3650)
    accrued = next(
        row["interest"]
        for row in late_interest(db, as_of="2026-03-15", annual_rate_bp=3650)["invoices"]
        if row["number"] == "INV-NEW"
    )
    already_billed = interest_billed(db, first, "INV-NEW")
    raised = second["invoices"][0]
    # The increment on INV-NEW itself, and nothing taken off for INV-OLD.
    assert raised["interest_cents"] == cents_of(accrued) - already_billed
    assert interest_billed(db, first, "INV-OLD") > 0


def test_one_customer_refused_does_not_stop_the_others_interest(db: Database, world: World) -> None:
    """A refusal is a line on the clerk's list, not a stopped month end."""
    from demurly.domain.bookings import open_booking
    from demurly.domain.moves import record_move
    from demurly.domain.registry import register_container, update_customer_terms
    from demurly.specs.enums import MoveKind

    other_box = "MSKU1234565"
    register_container(
        db, actor="setup", number=other_box, type_code=world.type_code, carrier_code=world.carrier
    )
    from demurly.domain.registry import register_customer

    register_customer(db, actor="setup", code="BETA", name="Beta Shipping")
    open_booking(
        db,
        actor="setup",
        code="BKG-2",
        customer_code="BETA",
        carrier_code=world.carrier,
        bl_number="BL-2002",
        vessel="Maersk Sealand",
        voyage="013W",
        opened_on="2026-01-01",
    )
    for _code, box, booking in (
        (world.customer, world.container, world.booking),
        ("BETA", other_box, "BKG-2"),
    ):
        for kind, day in ((MoveKind.DISCHARGE, "2026-01-05"), (MoveKind.GATE_OUT, "2026-01-12")):
            record_move(
                db,
                actor="gatehouse",
                container_number=box,
                booking_code=booking,
                kind=kind,
                location_code=world.port,
                occurred_on=day,
            )
        compute_period(
            db,
            actor="desk",
            container_number=box,
            booking_code=booking,
            kind=ChargeKind.DEMURRAGE,
        )
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-20")
    create_invoice(db, actor="billing", customer_code="BETA", issued_on="2026-01-20")

    update_customer_terms(db, actor="manager", code="BETA", credit_limit_cents=100)

    run = charge_interest(db, actor="desk", as_of="2026-03-01", annual_rate_bp=3650)
    billed = {item["customer"] for item in run["invoices"]}
    assert billed == {world.customer}
    assert [item["customer"] for item in run["refused"]] == ["BETA"]


def test_the_interest_command_prints_the_customers_it_could_notbill(
    db: Database, world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """A refusal that only lives in --json is a refusal nobody reads."""
    from demurly.cli.main import main

    invoice(db, world, number="INV-CLI", total="100.00", due_on="2026-01-10")
    from demurly.domain.registry import update_customer_terms

    update_customer_terms(db, actor="manager", code=world.customer, credit_limit_cents=100)
    code = main(
        [
            "--db",
            str(db.path),
            "invoice",
            "interest",
            "--rate",
            "36.50",
            "--as-of",
            "2026-03-01",
            "--actor",
            "desk",
        ]
    )
    assert code == 1
    printed = capsys.readouterr()
    shown = printed.out + printed.err
    assert "DEMU" in shown
    assert "limit" in shown.lower()


def test_a_deposit_is_not_counted_twice_when_interest_is_billed(db: Database, world: World) -> None:
    """The limit sees the money once: as a receipt, not also as a reduction of the charge."""
    from demurly.domain.registry import update_customer_terms

    update_customer_terms(db, actor="manager", code=world.customer, credit_limit_cents=12000)
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-02",
        amount="50.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="DEP-2",
        allow_credit=True,
    )
    invoice(db, world, number="INV-INT", total="100.00", due_on="2026-01-10")

    customer = organisation.get_customer(db.connection, world.customer)
    assert invoice_balances.outstanding_cents(db.connection, int(customer["id"])) == 10000

    run = charge_interest(db, actor="desk", as_of="2026-03-01", annual_rate_bp=3650)
    assert run["refused"] == []
    assert len(run["invoices"]) == 1

    after = invoice_balances.outstanding_cents(db.connection, int(customer["id"]))
    interest_cents = run["invoices"][0]["interest_cents"]
    vat_cents = cents_of(run["invoices"][0]["vat"])
    assert after == 10000 + interest_cents + vat_cents
    # The deposit is still held once, and the exposure is what is owed less it.
    from demurly.store import receipts

    assert receipts.credit_balance_cents(db.connection, int(customer["id"])) == 5000


def test_the_interest_report_for_a_past_day_ignores_a_later_payment(
    db: Database, world: World
) -> None:
    """Interest for a past date is the interest that had accrued by then."""
    invoice(db, world, number="INV-PAST-I", total="100.00", due_on="2026-01-10")
    report_before = late_interest(db, as_of="2026-02-01", annual_rate_bp=3650)
    first = next(row for row in report_before["invoices"] if row["number"] == "INV-PAST-I")
    assert first["days_late"] == 22

    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-20",
        amount="100.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TR-PAST",
        invoice_number="INV-PAST-I",
    )

    after = late_interest(db, as_of="2026-02-01", annual_rate_bp=3650)
    # The payment landed before the reporting date, so by 1 February nothing is late.
    assert after["invoices"] == []
    assert late_interest(db, as_of="2026-01-15", annual_rate_bp=3650)["invoices"] != []


def test_a_preview_shows_the_figure_without_raising_an_invoice(db: Database, world: World) -> None:
    """The figure a desk is shown before a run is the figure the run writes."""
    ship(db, world)
    bill(db, world)
    preview = preview_interest(db, as_of="2026-03-01", annual_rate_bp=1200)
    assert preview["preview"] is True
    assert preview["invoices"][0]["customer"] == world.customer
    kinds = [row["kind"] for row in billing.list_invoices(db.connection)]
    assert "interest" not in kinds

    charged = charge_interest(db, actor="desk", as_of="2026-03-01", annual_rate_bp=1200)
    assert charged["total_interest"] == preview["total_interest"]
    after = [row["kind"] for row in billing.list_invoices(db.connection)]
    assert after.count("interest") == len(charged["invoices"])
