"""How the money actually arrives: cash, transfer, card or paper."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.invoices import create_invoice
from demurly.domain.payment_methods import payment_methods
from demurly.domain.payments import record_payment, reverse_payment
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind, PaymentMethod
from demurly.store.db import Database


def _invoice(db: Database, world: World) -> dict:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    return create_invoice(
        db, actor="desk", customer_code=world.customer, issued_on="2026-01-24"
    ).invoice


def _pay(db: Database, world: World, *, amount: str, method: PaymentMethod, on: str) -> dict:
    return record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on=on,
        amount=amount,
        method=method,
        reference=f"REF-{amount}-{on}",
    )


def test_each_method_is_counted_with_its_share(db: Database, world: World) -> None:
    """The mix matters to the desk: paper means a drawer and a trip to the bank."""
    _invoice(db, world)
    _pay(db, world, amount="20.00", method=PaymentMethod.BANK_TRANSFER, on="2026-02-02")
    _pay(db, world, amount="10.00", method=PaymentMethod.CASH, on="2026-02-03")
    payload = payment_methods(db, as_of="2026-02-10")
    methods = {row["method"]: row for row in payload["by_method"]}
    assert methods["bank_transfer"]["share"] == 66.7
    assert methods["cash"]["share"] == 33.3
    assert payload["total"] == "30.00"


def test_a_reversed_receipt_is_not_money(db: Database, world: World) -> None:
    """A method's share is the share of what stayed in the bank."""
    _invoice(db, world)
    payment = _pay(db, world, amount="30.00", method=PaymentMethod.CARD, on="2026-02-02")
    reverse_payment(
        db,
        actor="cashier",
        payment_id=int(payment["payment"]["id"]),
        reversed_on="2026-02-05",
        reason="charged twice",
    )
    payload = payment_methods(db, as_of="2026-02-10")
    assert payload["total_cents"] == 0
    assert payload["by_method"] == []


def test_the_month_carries_the_methods_that_arrived(db: Database, world: World) -> None:
    _invoice(db, world)
    _pay(db, world, amount="30.00", method=PaymentMethod.CHEQUE, on="2026-02-02")
    payload = payment_methods(db, as_of="2026-02-10", months=2)
    february = next(row for row in payload["months"] if row["month"] == "2026-02")
    assert february["cheque"] == "30.00"
    assert february["cheque_share"] == 100.0


def test_the_mix_can_be_read_per_account(db: Database, world: World) -> None:
    """A customer who pays in cash is a different collection job from one who transfers."""
    _invoice(db, world)
    _pay(db, world, amount="20.00", method=PaymentMethod.CASH, on="2026-02-02")
    _pay(db, world, amount="10.00", method=PaymentMethod.BANK_TRANSFER, on="2026-02-03")
    payload = payment_methods(db, as_of="2026-02-10")
    account = payload["by_customer"][0]
    assert account["customer"] == world.customer
    assert account["main_method"] == "cash"
    assert account["amount"] == "30.00"


def test_the_account_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    _invoice(db, world)
    _pay(db, world, amount="10.00", method=PaymentMethod.CASH, on="2026-02-02")
    assert main(["--db", str(db.path), "report", "payment-methods", "--by-customer"]) == 0
    assert "cash" in capsys.readouterr().out


def test_the_mix_is_read_per_trade(db: Database, world: World) -> None:
    """A trade whose money arrives as paper needs a different follow-up."""
    _invoice(db, world)
    _pay(db, world, amount="10.00", method=PaymentMethod.BANK_TRANSFER, on="2026-02-05")
    payload = payment_methods(db, as_of="2026-02-28")
    segment = payload["by_segment"][0]
    assert segment["segment"] == "unassigned"
    assert segment["amount_cents"] == payload["total_cents"]
    assert main(["--db", str(db.path), "report", "payment-methods", "--by-segment"]) == 0
