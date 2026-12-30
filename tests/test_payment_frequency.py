"""An account paying once a quarter is on a schedule."""

from __future__ import annotations

from conftest import World
from demurly.domain.payment_frequency import payment_frequency
from demurly.domain.payments import record_payment
from demurly.specs.enums import PaymentMethod
from demurly.store.db import Database
from money_helpers import invoice


def _bill(db: Database, world: World, *, number: str, total: str) -> None:
    invoice(db, world, number=number, total=total, due_on="2026-02-01")


def _pay(db: Database, world: World, *, on: str, amount: str, reference: str) -> None:
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on=on,
        amount=amount,
        method=PaymentMethod.BANK_TRANSFER,
        reference=reference,
    )


def test_two_receipts_in_one_month_read_as_two_a_month(db: Database, world: World) -> None:
    _bill(db, world, number="INV-1", total="60.00")
    _pay(db, world, on="2026-02-02", amount="30.00", reference="TRX-1")
    _pay(db, world, on="2026-02-09", amount="30.00", reference="TRX-2")
    payload = payment_frequency(db)
    assert payload["count"] == 1
    assert payload["receipts"] == 2
    entry = payload["accounts"][0]
    assert entry["months"] == 1
    assert entry["per_month"] == 2.0
    assert entry["average"] == "30.00"
    assert entry["first_on"] == "2026-02-02"
    assert entry["last_on"] == "2026-02-09"


def test_an_account_with_no_receipts_is_left_out(db: Database, world: World) -> None:
    _bill(db, world, number="INV-1", total="60.00")
    payload = payment_frequency(db)
    assert payload["count"] == 0
    assert payload["amount"] == "0.00"
