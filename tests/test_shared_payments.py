"""A transfer that settles four bills is a customer paying a statement."""

from __future__ import annotations

from conftest import World
from demurly.domain.payments import record_payment
from demurly.domain.shared_payments import shared_payments
from demurly.specs.enums import PaymentMethod
from demurly.store.db import Database
from money_helpers import invoice


def _two_bills(db: Database, world: World) -> None:
    invoice(db, world, number="INV-1", total="30.00", due_on="2026-02-01")
    invoice(db, world, number="INV-2", total="20.00", due_on="2026-02-01")


def _pay(db: Database, world: World, *, amount: str, reference: str) -> None:
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-02",
        amount=amount,
        method=PaymentMethod.BANK_TRANSFER,
        reference=reference,
    )


def test_a_payment_covering_one_bill_is_not_shared(db: Database, world: World) -> None:
    _two_bills(db, world)
    _pay(db, world, amount="30.00", reference="TRX-1")
    payload = shared_payments(db)
    assert payload["count"] == 0
    assert payload["accounts"] == []


def test_a_payment_covering_two_bills_is_named(db: Database, world: World) -> None:
    _two_bills(db, world)
    _pay(db, world, amount="50.00", reference="TRX-2")
    payload = shared_payments(db)
    assert payload["count"] == 1
    assert payload["invoices"] == 2
    entry = payload["payments"][0]
    assert entry["reference"] == "TRX-2"
    assert entry["invoices"] == 2
    assert entry["amount"] == "50.00"
    assert entry["allocated"] == "50.00"
    assert payload["accounts"][0]["customer"] == world.customer
