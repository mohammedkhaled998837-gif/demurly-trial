"""An account paying four days late has a different payment run."""

from __future__ import annotations

from conftest import World
from demurly.domain.collection_lag import collection_lag
from demurly.domain.payments import record_payment
from demurly.specs.enums import PaymentMethod
from demurly.store.db import Database
from money_helpers import invoice


def _bill(db: Database, world: World, *, number: str = "INV-1", total: str = "50.00") -> None:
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


def test_a_bill_paid_after_its_due_day_shows_the_days(db: Database, world: World) -> None:
    _bill(db, world)
    _pay(db, world, on="2026-02-06", amount="50.00", reference="TRX-1")
    payload = collection_lag(db)
    assert payload["count"] == 1
    assert payload["invoices"] == 1
    assert payload["average_days"] == 5.0
    assert payload["late_accounts"] == 1
    assert payload["accounts"][0]["worst_days"] == 5


def test_a_bill_paid_early_is_negative(db: Database, world: World) -> None:
    _bill(db, world)
    _pay(db, world, on="2026-01-28", amount="50.00", reference="TRX-1")
    payload = collection_lag(db)
    assert payload["accounts"][0]["average_days"] == -4.0
    assert payload["late_accounts"] == 0
