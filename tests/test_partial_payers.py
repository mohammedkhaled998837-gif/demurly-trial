"""A bill paid in pieces is a customer paying what they can."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.partial_payers import partial_payers
from demurly.domain.payments import record_payment
from demurly.specs.enums import PaymentMethod
from demurly.store.db import Database
from money_helpers import bill


def _billed(db: Database, world: World) -> str:
    ship(db, world)
    return str(bill(db, world)["number"])


def _pay(db: Database, world: World, *, amount: str, reference: str) -> None:
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        amount=amount,
        method=PaymentMethod.BANK_TRANSFER,
        reference=reference,
    )


def test_one_payment_is_not_a_partial_payer(db: Database, world: World) -> None:
    _billed(db, world)
    _pay(db, world, amount="5.00", reference="TRX-1")
    payload = partial_payers(db)
    assert payload["count"] == 0
    assert payload["accounts"] == []


def test_two_payments_on_one_bill_are_named(db: Database, world: World) -> None:
    number = _billed(db, world)
    _pay(db, world, amount="5.00", reference="TRX-1")
    _pay(db, world, amount="5.00", reference="TRX-2")
    payload = partial_payers(db)
    assert payload["count"] == 1
    assert payload["pieces"] == 2
    entry = payload["invoices"][0]
    assert entry["invoice"] == number
    assert entry["pieces"] == 2
    assert entry["paid"] == "10.00"
    assert payload["accounts"][0]["customer"] == world.customer
