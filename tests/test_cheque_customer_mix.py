"""An account paying half its bill in paper is carried until the cheque clears."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.cheque_customer_mix import cheque_customer_mix
from demurly.domain.cheques import register_cheque
from demurly.domain.payments import record_payment
from demurly.specs.enums import PaymentMethod
from demurly.store.db import Database
from money_helpers import bill


def _billed(db: Database, world: World) -> str:
    ship(db, world)
    return str(bill(db, world)["number"])


def _cheque(db: Database, world: World, *, reference: str) -> None:
    register_cheque(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        due_on="2026-02-10",
        amount="10.00",
        reference=reference,
        bank="NBE",
    )


def _pay(db: Database, world: World, *, reference: str) -> None:
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        amount="10.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference=reference,
    )


def test_paper_and_transfers_split_the_share(db: Database, world: World) -> None:
    _billed(db, world)
    _cheque(db, world, reference="CHQ-1")
    _pay(db, world, reference="TRX-1")
    payload = cheque_customer_mix(db)
    assert payload["count"] == 1
    entry = payload["accounts"][0]
    assert entry["customer"] == world.customer
    assert entry["cheques"] == 1
    assert entry["receipts"] == 1
    assert entry["paper_share"] == 50.0
    assert payload["paper_share"] == 50.0


def test_an_account_with_no_money_is_left_out(db: Database, world: World) -> None:
    ship(db, world)
    payload = cheque_customer_mix(db)
    assert payload["count"] == 0
    assert payload["accounts"] == []
