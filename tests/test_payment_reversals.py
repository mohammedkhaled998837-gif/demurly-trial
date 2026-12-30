"""Returned receipts: a bounced cheque puts the invoice back in the open."""

from __future__ import annotations

from pathlib import Path

import pytest

from conftest import World, ship
from demurly.domain.invoices import create_invoice
from demurly.domain.money import format_cents
from demurly.domain.payments import record_payment, reverse_payment
from demurly.domain.period_admin import compute_period
from demurly.domain.statement import statement as customer_statement
from demurly.specs.enums import ChargeKind, PaymentMethod
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import invoice_balances, receipts
from demurly.store.db import Database


def _invoice_with_payment(db: Database, world: World) -> dict:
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
        amount="30.00",
        method=PaymentMethod.CHEQUE,
        reference="CHQ-9001",
        invoice_number=invoice.invoice["number"],
    )
    return invoice.invoice


def test_a_reversal_puts_the_invoice_back_in_the_open(db: Database, world: World) -> None:
    invoice = _invoice_with_payment(db, world)
    from demurly.store import billing

    assert billing.get_invoice(db.connection, invoice["number"])["status"] == "paid"
    result = reverse_payment(
        db,
        actor="cashier",
        payment_id=1,
        reversed_on="2026-02-10",
        reason="cheque returned by the bank",
    )
    assert result["payment"]["id"] == 1
    assert result["reversal"]["reason"] == "cheque returned by the bank"
    statement = customer_statement(db, customer_code=world.customer, as_of="2026-03-01")
    assert format_cents(statement["outstanding_cents"]) == "30.00"
    assert [row["number"] for row in statement["invoices"]] == [invoice["number"]]


def test_a_reversal_leaves_the_receipt_and_its_allocations_in_the_ledger(
    db: Database, world: World
) -> None:
    _invoice_with_payment(db, world)
    reverse_payment(db, actor="cashier", payment_id=1, reversed_on="2026-02-10", reason="returned")

    conn = db.connection
    assert receipts.get_payment(conn, 1)["amount_cents"] == 3000
    assert receipts.allocations_for_payment(conn, 1)
    assert invoice_balances.paid_cents(conn, 1) == 0


def test_a_second_reversal_of_the_same_receipt_is_refused(db: Database, world: World) -> None:
    _invoice_with_payment(db, world)
    reverse_payment(db, actor="cashier", payment_id=1, reversed_on="2026-02-10", reason="returned")
    with pytest.raises(DemurlyError) as caught:
        reverse_payment(db, actor="cashier", payment_id=1, reversed_on="2026-02-11", reason="again")
    assert caught.value.code is ErrorCode.PAYMENT_STATE


def test_a_reversal_of_an_unknown_receipt_is_refused(db: Database, world: World) -> None:
    with pytest.raises(DemurlyError) as caught:
        reverse_payment(
            db, actor="cashier", payment_id=404, reversed_on="2026-02-10", reason="nothing"
        )
    assert caught.value.code is ErrorCode.NOT_FOUND


def test_a_reversed_receipt_stops_counting_in_the_money_gauges(db: Database, world: World) -> None:
    from demurly.store import reports

    _invoice_with_payment(db, world)
    before = reports.money_gauges(db.connection)["paid_cents"]
    reverse_payment(db, actor="cashier", payment_id=1, reversed_on="2026-02-10", reason="returned")
    after = reports.money_gauges(db.connection)["paid_cents"]
    assert before == 3000
    assert after == 0


def test_the_doctor_accepts_a_reversed_receipt(db: Database, world: World) -> None:
    from demurly.domain.admin import diagnose

    _invoice_with_payment(db, world)
    reverse_payment(db, actor="cashier", payment_id=1, reversed_on="2026-02-10", reason="returned")
    report = diagnose(db)
    assert report["ok"] is True


def test_the_cli_reverses_a_receipt_and_lists_the_invoice_it_released(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], world: World
) -> None:
    from demurly.store.db import Database
    from test_cli import run, seed

    db_path = tmp_path / "cli.db"
    seed(capsys, db_path, world)
    db = Database.open(db_path)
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
        amount="30.00",
        method=PaymentMethod.CHEQUE,
        reference="CHQ-9001",
        invoice_number=invoice.invoice["number"],
    )
    code, out, err = run(
        capsys,
        "--db",
        str(db_path),
        "--json",
        "payment",
        "reverse",
        "--id",
        "1",
        "--reversed-on",
        "2026-02-10",
        "--reason",
        "returned",
        "--actor",
        "cashier",
    )
    assert code == 0, err
    assert '"released_invoices"' in out
