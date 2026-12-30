"""A book of small receipts is keyed all day."""

from __future__ import annotations

from conftest import World
from demurly.domain.payment_size_mix import payment_size_mix
from demurly.domain.payments import record_payment
from demurly.specs.enums import PaymentMethod
from demurly.store.db import Database
from money_helpers import invoice


def _billed(db: Database, world: World, *, total: str = "50.00", number: str = "INV-1") -> None:
    invoice(db, world, number=number, total=total, due_on="2026-02-01")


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


def test_a_small_receipt_lands_in_its_band(db: Database, world: World) -> None:
    _billed(db, world)
    _pay(db, world, amount="50.00", reference="TRX-1")
    payload = payment_size_mix(db)
    assert payload["receipts"] == 1
    assert payload["amount"] == "50.00"
    assert payload["average"] == "50.00"
    assert payload["bands"][0]["band"] == "under 100"
    assert payload["bands"][0]["share"] == 100.0


def test_two_sizes_split_the_money(db: Database, world: World) -> None:
    _billed(db, world)
    _billed(db, world, total="200.00", number="INV-2")
    _pay(db, world, amount="50.00", reference="TRX-1")
    _pay(db, world, amount="200.00", reference="TRX-2")
    payload = payment_size_mix(db)
    assert payload["receipts"] == 2
    assert payload["amount"] == "250.00"
    counts = {row["band"]: row["receipts"] for row in payload["bands"]}
    assert counts["under 100"] == 1
    assert counts["100 to 999"] == 1
    assert round(sum(row["share"] for row in payload["bands"]), 1) == 100.0
