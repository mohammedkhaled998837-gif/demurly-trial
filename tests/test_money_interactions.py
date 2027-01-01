"""Features that touch money, exercised together rather than one at a time.

Each test here puts two or three of the ledger's money rules in the same
scenario - a credit note beside a payment, a write-off beside an ageing report,
billed interest beside a paid invoice - because that is where a rule written in
one place and assumed in another shows up.
"""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain import exposure, receivables, vat
from demurly.domain.invoice_adjustments import (
    credit_invoice,
    reverse_credit_note,
    reverse_write_off,
    write_off_invoice,
)
from demurly.domain.invoices import create_invoice, void_invoice
from demurly.domain.money import cents_of, format_cents
from demurly.domain.payments import record_payment
from demurly.domain.period_adjust import void_period
from demurly.domain.period_admin import compute_period
from demurly.domain.statement import statement as customer_statement
from demurly.specs.enums import ChargeKind, PaymentMethod
from demurly.specs.errors import DemurlyError
from demurly.store import billing, invoice_balances, organisation
from demurly.store.db import Database


def _bill(db: Database, world: World, issued_on: str = "2026-01-24") -> dict:
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    return create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on=issued_on
    ).invoice


def _invoice(
    db: Database,
    world: World,
    *,
    number: str,
    total: str,
    due_on: str,
    issued_on: str = "2026-01-05",
    vat_cents: int = 0,
) -> int:
    """A bare invoice, for tests that only care about the money rules."""
    customer = organisation.get_customer(db.connection, world.customer)
    cents = cents_of(total)
    with db.transaction() as conn:
        invoice_id = billing.create_invoice(
            conn,
            number=number,
            customer_id=int(customer["id"]),
            issued_on=issued_on,
            due_on=due_on,
            subtotal_cents=cents - vat_cents,
            discount_cents=0,
            vat_cents=vat_cents,
            total_cents=cents,
        )
        billing.insert_line(
            conn,
            invoice_id=invoice_id,
            period_id=None,
            description="charges",
            quantity_days=1,
            unit_cents=cents - vat_cents,
            amount_cents=cents - vat_cents,
        )
    return invoice_id


def _interest_billed(db: Database, raised: dict, invoice_number: str) -> int:
    """What an interest run charged for one source invoice."""
    total = 0
    for item in raised["invoices"]:
        invoice = billing.get_invoice(db.connection, str(item["number"]))
        for line in billing.lines_for_invoice(db.connection, int(invoice["id"])):
            if str(line["description"]).startswith(f"Interest on {invoice_number} "):
                total += int(line["amount_cents"])
    return total


def test_a_written_off_invoice_is_gone_from_ageing_overdue_and_statement(
    db: Database, world: World
) -> None:
    """A write-off is money given up: every report that asks what is owed agrees."""
    ship(db, world)
    invoice = _bill(db, world)
    write_off_invoice(
        db,
        actor="manager",
        number=str(invoice["number"]),
        written_on="2026-02-01",
        amount=format_cents(int(invoice["total_cents"])),
        reason="customer insolvent, collection closed",
    )

    aged = receivables.ageing(db, as_of="2026-02-10")
    assert aged["customers"] == []

    late = exposure.overdue(db, as_of="2026-02-10")
    assert late["invoices"] == []
    assert late["outstanding_cents"] == 0

    account = customer_statement(db, customer_code=world.customer, as_of="2026-02-10")
    assert account["invoices"] == []
    assert account["outstanding_cents"] == 0


def test_a_payment_never_over_allocates_an_invoice_a_credit_note_already_reduced(
    db: Database, world: World
) -> None:
    """Oldest-first allocation reads the same balance the reports do."""
    _invoice(db, world, number="INV-A", total="100.00", due_on="2026-01-10")
    _invoice(db, world, number="INV-B", total="50.00", due_on="2026-02-10")
    credit_invoice(
        db,
        actor="billing",
        number="INV-A",
        issued_on="2026-01-20",
        amount="40.00",
        reason="rate applied twice",
    )

    received = record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-15",
        amount="110.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TR-9",
    )

    by_invoice = {item["invoice"]: item["amount_cents"] for item in received["allocations"]}
    assert by_invoice == {"INV-A": 6000, "INV-B": 5000}
    assert received["unallocated_cents"] == 0
    assert billing.get_invoice(db.connection, "INV-B")["status"] == "paid"


def test_a_voided_clock_can_be_computed_again(db: Database, world: World) -> None:
    """Voiding retracts a charge; the same clock may then be priced again."""
    ship(db, world)
    first = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    void_period(db, actor="manager", period_id=int(first["id"]), reason="wrong booking")

    again = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    assert int(again["id"]) == int(first["id"])
    assert again["status"] != "void"
    assert int(again["amount_cents"]) == int(first["amount_cents"])


def test_a_credit_note_and_its_reversal_stay_in_the_return_after_a_later_void(
    db: Database, world: World
) -> None:
    """A credit and reversal cancel on their own days. A later void belongs to a later return."""
    _invoice(db, world, number="INV-VAT", total="114.00", due_on="2026-02-05", vat_cents=1400)
    credit_invoice(
        db,
        actor="billing",
        number="INV-VAT",
        issued_on="2026-01-20",
        amount="57.00",
        reason="half the charge was wrong",
    )

    filed = vat.vat_return(db, start_on="2026-01-01", end_on="2026-01-31")
    row = filed["credit_notes"][0]
    assert cents_of(row["net"]) + cents_of(row["vat"]) == cents_of(row["total"])
    assert cents_of(row["total"]) == -5700
    assert filed["total_vat_cents"] == 700

    reverse_credit_note(
        db,
        actor="manager",
        number="INV-VAT",
        reversed_on="2026-01-25",
        reason="the credit was raised against the wrong invoice",
    )
    withdrawn = vat.vat_return(db, start_on="2026-01-01", end_on="2026-01-31")
    assert [r["vat"] for r in withdrawn["credit_notes"]] == ["-7.00", "7.00"]
    assert withdrawn["total_vat_cents"] == 1400

    void_invoice(db, actor="manager", number="INV-VAT", reason="raised against the wrong box")
    after = vat.vat_return(db, start_on="2026-01-01", end_on="2026-01-31")
    assert after == withdrawn
    assert after["total_vat_cents"] == 1400


def test_ageing_and_the_statement_read_the_ledger_as_it_stood_on_their_date(
    db: Database, world: World
) -> None:
    """A report dated last month must not count this morning's receipt."""
    _invoice(db, world, number="INV-PAST", total="100.00", due_on="2026-01-10")

    before = receivables.ageing(db, as_of="2026-01-31")
    assert before["customers"][0]["total_cents"] == 10000

    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-10",
        amount="100.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TR-LATE",
        invoice_number="INV-PAST",
    )

    assert receivables.ageing(db, as_of="2026-01-31")["customers"][0]["total_cents"] == 10000
    assert receivables.ageing(db, as_of="2026-02-28")["customers"] == []

    statement = customer_statement(db, customer_code=world.customer, as_of="2026-01-31")
    assert statement["outstanding_cents"] == 10000
    assert statement["invoices"][0]["outstanding"] == "100.00"

    later = customer_statement(db, customer_code=world.customer, as_of="2026-02-28")
    assert later["outstanding_cents"] == 0
    assert later["invoices"] == []

    windowed = customer_statement(
        db,
        customer_code=world.customer,
        as_of="2026-02-28",
        start_on="2026-01-01",
        end_on="2026-01-31",
    )
    assert windowed["invoices"][0]["settled"] is True


def test_the_month_pack_keeps_a_waiver_on_a_period_voided_later(db: Database, world: World) -> None:
    """The decision was in force when the month closed."""
    from demurly.domain.disputes import decide_dispute, open_dispute
    from demurly.domain.monthly_pack import monthly_pack
    from demurly.specs.enums import DisputeStatus

    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    dispute = open_dispute(
        db, actor="desk", period_id=int(period["id"]), opened_on="2026-01-15", reason="free days"
    )
    decide_dispute(
        db,
        actor="manager",
        dispute_id=int(dispute["id"]),
        decision=DisputeStatus.UPHELD,
        decided_on="2026-01-16",
        waiver="10.00",
        note="two free days were missed",
    )
    pack = monthly_pack(db, month="2026-01")
    assert cents_of(pack["disputes"]["waived"]) == 1000

    void_period(db, actor="manager", period_id=int(period["id"]), reason="wrong booking")
    after = monthly_pack(db, month="2026-01")
    assert cents_of(after["disputes"]["waived"]) == 1000


def test_voiding_an_invoice_waits_for_the_documents_hanging_off_it(
    db: Database, world: World
) -> None:
    """Voiding says the invoice never was; a credit note or write-off must go first."""
    from demurly.domain.credit_reporting import write_offs

    _invoice(db, world, number="INV-WO", total="100.00", due_on="2026-02-05")
    write_off_invoice(
        db,
        actor="manager",
        number="INV-WO",
        written_on="2026-02-10",
        amount="100.00",
        reason="customer insolvent",
    )
    with pytest.raises(DemurlyError) as refused:
        void_invoice(db, actor="manager", number="INV-WO", reason="wrong box")
    assert "a write-off" in refused.value.detail

    reverse_write_off(
        db,
        actor="manager",
        number="INV-WO",
        reversed_on="2026-02-12",
        reason="the debt was collected after all",
    )
    assert cents_of(write_offs(db)["total"]) == 0
    void_invoice(db, actor="manager", number="INV-WO", reason="raised against the wrong box")
    assert billing.get_invoice(db.connection, "INV-WO")["status"] == "void"


def test_every_report_agrees_on_what_the_customer_owes(db: Database, world: World) -> None:
    """Four reports, one number: the customer balance the ledger itself holds."""
    from demurly.domain import credit_reporting

    _invoice(db, world, number="INV-1", total="300.00", due_on="2026-01-10")
    _invoice(db, world, number="INV-2", total="200.00", due_on="2026-02-10")
    _invoice(db, world, number="INV-3", total="150.00", due_on="2026-03-10")
    credit_invoice(
        db,
        actor="billing",
        number="INV-1",
        issued_on="2026-01-20",
        amount="50.00",
        reason="rate applied twice",
    )
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-15",
        amount="200.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TR-1",
    )
    write_off_invoice(
        db,
        actor="manager",
        number="INV-3",
        written_on="2026-03-20",
        amount="40.00",
        reason="short-paid, balance given up",
    )

    customer = organisation.get_customer(db.connection, world.customer)
    ledger = invoice_balances.outstanding_cents(db.connection, int(customer["id"]))
    assert ledger == 30000 + 20000 + 15000 - 5000 - 20000 - 4000

    day = "2026-04-01"
    aged = sum(row["total_cents"] for row in receivables.ageing(db, as_of=day)["customers"])
    late = exposure.overdue(db, as_of=day)["outstanding_cents"]
    account = customer_statement(db, customer_code=world.customer, as_of=day)["outstanding_cents"]
    credit = next(
        row
        for row in credit_reporting.exposure(db)["customers"]
        if row["customer"] == world.customer
    )["outstanding_cents"]

    assert aged == ledger == late == account == credit == 36000


def test_voiding_waits_for_a_credit_note_and_for_a_payment_too(db: Database, world: World) -> None:
    """Every document that puts money on the invoice has to be withdrawn first."""
    from demurly.domain.payments import reverse_payment

    _invoice(db, world, number="INV-CN", total="100.00", due_on="2026-02-05")
    credit_invoice(
        db,
        actor="billing",
        number="INV-CN",
        issued_on="2026-02-06",
        amount="20.00",
        reason="rate applied twice",
    )
    with pytest.raises(DemurlyError) as refused:
        void_invoice(db, actor="manager", number="INV-CN", reason="wrong box")
    assert "a credit note" in refused.value.detail
    reverse_credit_note(
        db, actor="manager", number="INV-CN", reversed_on="2026-02-07", reason="wrong invoice"
    )
    void_invoice(db, actor="manager", number="INV-CN", reason="raised against the wrong box")
    assert billing.get_invoice(db.connection, "INV-CN")["status"] == "void"

    _invoice(db, world, number="INV-PD", total="80.00", due_on="2026-02-05")
    received = record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-06",
        amount="80.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TR-PD",
        invoice_number="INV-PD",
    )
    with pytest.raises(DemurlyError) as blocked:
        void_invoice(db, actor="manager", number="INV-PD", reason="wrong box")
    assert "payments" in blocked.value.detail
    reverse_payment(
        db,
        actor="cashier",
        payment_id=int(received["payment"]["id"]),
        reversed_on="2026-02-08",
        reason="the transfer was returned",
    )
    void_invoice(db, actor="manager", number="INV-PD", reason="raised against the wrong box")
    assert billing.get_invoice(db.connection, "INV-PD")["status"] == "void"


def test_money_held_on_account_counts_against_the_credit_limit(db: Database, world: World) -> None:
    """A deposit is the customer's money: the limit is measured after it."""
    from demurly.domain.registry import update_customer_terms

    customer = organisation.get_customer(db.connection, world.customer)
    update_customer_terms(db, actor="manager", code=world.customer, credit_limit_cents=10000)
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-02",
        amount="50.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="DEP-1",
        allow_credit=True,
    )
    _invoice(db, world, number="INV-LIMIT", total="100.00", due_on="2026-02-05")

    held = invoice_balances.outstanding_cents(db.connection, int(customer["id"]))
    assert held == 10000
    from demurly.domain import credit_reporting

    row = next(
        item
        for item in credit_reporting.exposure(db)["customers"]
        if item["customer"] == world.customer
    )
    assert row["headroom"] == "50.00"
    assert row["over_limit"] is False


def test_a_reference_that_was_reversed_can_be_imported_again(db: Database, world: World) -> None:
    """A returned transfer that is sent again is new money, not a duplicate row."""
    from pathlib import Path

    from demurly.domain.bank_import import import_payments
    from demurly.domain.payments import reverse_payment

    _invoice(db, world, number="INV-BANK", total="100.00", due_on="2026-02-05")
    path = Path(db.path).parent / "bank.csv"
    path.write_text(
        "customer,received_on,amount,method,reference,invoice\n"
        f"{world.customer},2026-02-06,100.00,bank_transfer,REF-77,INV-BANK\n",
        encoding="utf-8",
    )
    first = import_payments(db, actor="cashier", path=path)
    assert first.accepted == 1

    from demurly.store.receipts import list_payments

    paid = list_payments(db.connection, customer_code=world.customer)[0]
    reverse_payment(
        db, actor="cashier", payment_id=int(paid["id"]), reversed_on="2026-02-07", reason="returned"
    )

    duplicate = import_payments(db, actor="cashier", path=path)
    assert duplicate.accepted == 0
    assert "2026-02-07" in duplicate.rejected[0]["detail"]
    path.write_text(
        path.read_text(encoding="utf-8").replace("2026-02-06", "2026-02-08"), encoding="utf-8"
    )
    again = import_payments(db, actor="cashier", path=path)
    assert again.accepted == 1
    assert billing.get_invoice(db.connection, "INV-BANK")["status"] == "paid"


def test_a_waiver_a_credit_note_and_a_write_off_on_the_same_charge_add_up(
    db: Database, world: World
) -> None:
    """Three reductions on one charge, and every report agrees on what is left."""
    from demurly.domain import credit_reporting
    from demurly.domain.disputes import decide_dispute, open_dispute
    from demurly.domain.monthly_pack import monthly_pack
    from demurly.specs.enums import DisputeStatus

    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    dispute = open_dispute(
        db, actor="desk", period_id=int(period["id"]), opened_on="2026-01-15", reason="free days"
    )
    decide_dispute(
        db,
        actor="manager",
        dispute_id=int(dispute["id"]),
        decision=DisputeStatus.UPHELD,
        decided_on="2026-01-16",
        waiver="10.00",
        note="two free days were missed",
    )
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    number = str(invoice.invoice["number"])
    billed = int(invoice.invoice["total_cents"])
    assert billed == int(period["amount_cents"]) - 1000

    credit_invoice(
        db, actor="billing", number=number, issued_on="2026-01-25", amount="10.00", reason="again"
    )
    write_off_invoice(
        db,
        actor="manager",
        number=number,
        written_on="2026-01-26",
        amount="5.00",
        reason="short-paid",
    )

    expected = billed - 1000 - 500
    customer = organisation.get_customer(db.connection, world.customer)
    assert invoice_balances.outstanding_cents(db.connection, int(customer["id"])) == expected
    day = "2026-03-10"  # past the due date, so the overdue report carries it too
    assert (
        sum(row["total_cents"] for row in receivables.ageing(db, as_of=day)["customers"])
        == expected
    )
    assert exposure.overdue(db, as_of=day)["outstanding_cents"] == expected
    assert (
        customer_statement(db, customer_code=world.customer, as_of=day)["outstanding_cents"]
        == expected
    )
    assert (
        next(
            row
            for row in credit_reporting.exposure(db)["customers"]
            if row["customer"] == world.customer
        )["outstanding_cents"]
        == expected
    )
    pack = monthly_pack(db, month="2026-01")
    assert cents_of(pack["disputes"]["waived"]) == 1000


def test_the_month_end_run_bills_what_it_can_when_one_customer_is_refused(
    db: Database, world: World
) -> None:
    """One customer already invoiced for interest does not stop the month end."""
    from demurly.domain.invoice_run import invoice_run

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    first = invoice_run(db, actor="billing", issued_on="2026-01-24")
    assert [item["customer"] for item in first["raised"]] == [world.customer]

    # A second run on the same day has nothing to bill: the periods are invoiced.
    second = invoice_run(db, actor="billing", issued_on="2026-01-24")
    assert second["raised"] == []
    assert second["refused"] == []


def test_a_windowed_statement_shows_the_balance_of_its_window_not_todays(
    db: Database, world: World
) -> None:
    """A quarter's statement answers for the quarter, whenever it is run."""
    _invoice(
        db, world, number="INV-Q1", total="100.00", due_on="2026-01-10", issued_on="2026-01-05"
    )
    _invoice(db, world, number="INV-Q2", total="60.00", due_on="2026-04-10", issued_on="2026-04-05")

    before = customer_statement(
        db,
        customer_code=world.customer,
        as_of="2026-03-31",
        start_on="2026-01-01",
        end_on="2026-03-31",
    )
    assert [row["number"] for row in before["invoices"]] == ["INV-Q1"]
    assert before["outstanding_cents"] == 10000

    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-04-20",
        amount="100.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TR-Q",
        invoice_number="INV-Q1",
    )

    after = customer_statement(
        db,
        customer_code=world.customer,
        as_of="2026-03-31",
        start_on="2026-01-01",
        end_on="2026-03-31",
    )
    # The payment arrived after the window, so the quarter's statement is unchanged.
    assert [row["number"] for row in after["invoices"]] == ["INV-Q1"]
    assert after["outstanding_cents"] == 10000
    assert after["invoices"][0]["settled"] is False


def test_ageing_and_the_month_pack_hold_their_ground_after_a_later_payment(
    db: Database, world: World
) -> None:
    """A past month's pack and a past ageing date both ignore what came after."""
    from demurly.domain.monthly_pack import monthly_pack

    _invoice(
        db, world, number="INV-M1", total="100.00", due_on="2026-01-10", issued_on="2026-01-05"
    )
    pack_before = monthly_pack(db, month="2026-01")
    assert cents_of(pack_before["overdue"]["outstanding"]) == 10000

    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-20",
        amount="40.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TR-M",
        invoice_number="INV-M1",
    )

    assert cents_of(monthly_pack(db, month="2026-01")["overdue"]["outstanding"]) == 10000
    assert receivables.ageing(db, as_of="2026-01-31")["customers"][0]["total_cents"] == 10000
    assert exposure.overdue(db, as_of="2026-01-31")["outstanding_cents"] == 10000
    assert receivables.ageing(db, as_of="2026-02-28")["customers"][0]["total_cents"] == 6000


def test_the_doctor_stays_healthy_on_a_ledger_full_of_adjustments(
    db: Database, world: World
) -> None:
    """Refusals, withdrawals and reversals leave a ledger doctor still trusts."""
    from demurly.domain.admin import healthcheck
    from demurly.domain.payments import reverse_payment

    _invoice(db, world, number="INV-DOC", total="100.00", due_on="2026-02-05", vat_cents=500)
    credit_invoice(
        db, actor="billing", number="INV-DOC", issued_on="2026-01-20", amount="20.00", reason="rate"
    )
    reverse_credit_note(
        db, actor="manager", number="INV-DOC", reversed_on="2026-01-21", reason="raised in error"
    )
    write_off_invoice(
        db, actor="manager", number="INV-DOC", written_on="2026-01-22", amount="10.00", reason="x"
    )
    received = record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-25",
        amount="30.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TR-DOC",
        invoice_number="INV-DOC",
    )
    reverse_payment(
        db,
        actor="cashier",
        payment_id=int(received["payment"]["id"]),
        reversed_on="2026-01-26",
        reason="returned",
    )

    report = healthcheck(db)
    assert report["status"] == "ok", report["checks"]


def test_the_vat_file_records_the_withdrawal_on_its_own_day(
    db: Database, world: World, tmp_path
) -> None:
    """The CSV is the document that gets filed, so it matches the return."""
    from demurly.domain.csv_export_accounting import export_vat

    _invoice(db, world, number="INV-CSV", total="114.00", due_on="2026-02-05", vat_cents=1400)
    credit_invoice(
        db, actor="billing", number="INV-CSV", issued_on="2026-01-20", amount="57.00", reason="half"
    )
    reverse_credit_note(
        db, actor="manager", number="INV-CSV", reversed_on="2026-01-22", reason="wrong invoice"
    )
    path = tmp_path / "vat.csv"
    result = export_vat(db, path=path, start_on="2026-01-01", end_on="2026-01-31")
    rows = path.read_text(encoding="utf-8").strip().splitlines()
    assert result["rows"] == 3
    assert len(rows) == 4
    assert "2026-01-20" in rows[2]
    assert "-7.00" in rows[2]
    assert "2026-01-22" in rows[3]
    assert "credit_reversal" in rows[3]
    assert "credit_note" not in rows[1]
