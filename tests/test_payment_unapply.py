"""Taking one receipt off one invoice, without touching the money."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.invoices import create_invoice, invoice_view
from demurly.domain.payments import record_payment, reverse_payment, unapply_payment
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind, PaymentMethod
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def _invoice(db: Database, world: World) -> str:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    created = create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    return str(created.invoice["number"])


def _pay(db: Database, world: World, *, amount: str = "10.00") -> int:
    payment = record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-05",
        amount=amount,
        method=PaymentMethod.BANK_TRANSFER,
        reference=f"REF-UA-{amount}",
    )
    return int(payment["payment"]["id"])


def test_the_money_leaves_the_invoice_and_stays_with_the_customer(
    db: Database, world: World
) -> None:
    """Money on the wrong bill is a keying mistake, not a returned payment."""
    number = _invoice(db, world)
    payment_id = _pay(db, world)
    result = unapply_payment(
        db,
        actor="credit-control",
        payment_id=payment_id,
        invoice_number=number,
        reason="applied to the wrong invoice",
    )
    assert result["amount"] == "10.00"
    assert result["remaining_unapplied_cents"] == 1000
    from demurly.domain.balances import invoice_due_cents

    invoice = invoice_view(db, number)["invoice"]
    assert invoice_due_cents(db.connection, int(invoice["id"])) == 3000


def test_a_payment_not_on_that_invoice_is_refused(db: Database, world: World) -> None:
    _invoice(db, world)
    payment_id = _pay(db, world)
    with pytest.raises(DemurlyError) as refusal:
        unapply_payment(
            db,
            actor="credit-control",
            payment_id=payment_id,
            invoice_number="INV-NOPE",
            reason="wrong bill",
        )
    assert refusal.value.code == ErrorCode.INVALID_VALUE


def test_a_reversed_receipt_has_nothing_to_take_off(db: Database, world: World) -> None:
    number = _invoice(db, world)
    payment_id = _pay(db, world)
    reverse_payment(
        db, actor="cashier", payment_id=payment_id, reversed_on="2026-02-06", reason="bounced"
    )
    with pytest.raises(DemurlyError) as refusal:
        unapply_payment(
            db,
            actor="credit-control",
            payment_id=payment_id,
            invoice_number=number,
            reason="wrong bill",
        )
    assert refusal.value.code == ErrorCode.PAYMENT_STATE


def test_the_unapply_reaches_the_parser(db: Database, world: World) -> None:
    number = _invoice(db, world)
    payment_id = _pay(db, world)
    assert (
        main(
            [
                "--db",
                str(db.path),
                "payment",
                "unapply",
                "--id",
                str(payment_id),
                "--invoice",
                number,
                "--reason",
                "wrong bill",
                "--actor",
                "credit-control",
            ]
        )
        == 0
    )
