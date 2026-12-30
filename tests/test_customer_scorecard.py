"""One line per account, read at a glance."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.customer_scorecard import customer_scorecard
from demurly.domain.payments import record_payment
from demurly.specs.enums import PaymentMethod
from demurly.store.db import Database
from money_helpers import bill


def _billed(db: Database, world: World) -> str:
    ship(db, world)
    return str(bill(db, world)["number"])


def test_a_bill_that_is_still_open_shows_as_open(db: Database, world: World) -> None:
    _billed(db, world)
    payload = customer_scorecard(db)
    assert payload["count"] == 1
    account = payload["accounts"][0]
    assert account["customer"] == world.customer
    assert account["invoices"] == 1
    assert account["billed"] == account["open"]
    assert account["settled"] == "0.00"
    assert payload["billed"] == payload["open"]


def test_a_receipt_moves_the_open_balance_down(db: Database, world: World) -> None:
    number = _billed(db, world)
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        amount="5.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TRX-1",
    )
    payload = customer_scorecard(db)
    account = payload["accounts"][0]
    assert int(account["open_cents"]) == int(account["billed_cents"]) - 500
    assert account["settled"] == "5.00"
    assert account["invoices"] == 1
    assert number
