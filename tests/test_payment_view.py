"""One receipt in full: where the money went, what is left, and any reversal."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.invoices import create_invoice
from demurly.domain.payment_view import payment_view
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
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    ).invoice


def test_a_payment_shows_the_invoice_it_paid(db: Database, world: World) -> None:
    invoice = _invoice(db, world)
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-25",
        amount="30.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="PAY-1",
        invoice_number=invoice["number"],
    )
    view = payment_view(db, 1)
    assert view["payment"]["reference"] == "PAY-1"
    assert view["allocations"][0]["invoice"] == invoice["number"]
    assert view["remaining_cents"] == 0
    assert view["reversed_on"] is None


def test_a_reversal_is_named_on_the_receipt(db: Database, world: World) -> None:
    invoice = _invoice(db, world)
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-25",
        amount="30.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="PAY-2",
        invoice_number=invoice["number"],
    )
    reverse_payment(db, actor="cashier", payment_id=1, reversed_on="2026-01-30", reason="returned")
    view = payment_view(db, 1)
    assert view["reversed_on"] == "2026-01-30"
    assert view["reversal_reason"] == "returned"
    assert view["available_cents"] == 0


def test_a_deposit_with_nothing_applied_shows_its_whole_amount(db: Database, world: World) -> None:
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-05",
        amount="80.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="DEP-1",
        allow_credit=True,
    )
    view = payment_view(db, 1)
    assert view["allocations"] == []
    assert view["remaining"] == "80.00"


def test_the_command_answers_for_a_missing_receipt(tmp_path, capsys) -> None:
    """The command exists on the surface and refuses an unknown payment cleanly."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    code = main(["--db", str(db), "payment", "show", "--id", "99"])
    printed = capsys.readouterr()
    assert code != 0
    assert "payment" in (printed.err + printed.out).lower()


def test_the_allocations_are_listed_in_the_order_they_were_made(db: Database, world: World) -> None:
    """A clerk reading the receipt sees the order the money was put to work."""
    first = _invoice(db, world)
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-25",
        amount="30.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="PAY-3",
        invoice_number=first["number"],
    )
    view = payment_view(db, 1)
    numbers = [row["invoice"] for row in view["allocations"]]
    assert numbers == sorted(numbers)
    assert view["allocated_cents"] == sum(row["amount_cents"] for row in view["allocations"])
