"""A credit balance is the customer's money in the desk's hands."""

from __future__ import annotations

from conftest import World
from demurly.cli.main import main
from demurly.domain.credit_balance_mix import credit_balance_mix
from demurly.domain.payments import record_payment
from demurly.specs.enums import PaymentMethod
from demurly.store.db import Database


def test_an_account_with_nothing_on_account_is_left_out(db: Database, world: World) -> None:
    payload = credit_balance_mix(db)
    assert payload["count"] == 0
    assert payload["balance"] == "0.00"


def test_a_settled_bill_leaves_nothing_on_account(db: Database, world: World) -> None:
    from money_helpers import invoice

    invoice(db, world, number="INV-1", total="5.00", due_on="2026-02-01")
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        amount="5.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TRX-1",
    )
    payload = credit_balance_mix(db)
    assert payload["count"] == 0
    assert payload["balance"] == "0.00"


def test_the_mix_reaches_the_parser(db: Database, world: World, capsys) -> None:
    assert main(["--db", str(db.path), "report", "credit-balance-mix"]) == 0
    assert "balance" in capsys.readouterr().out
