"""A promise the money has answered closes itself."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.invoices import create_invoice
from demurly.domain.payments import record_payment
from demurly.domain.period_admin import compute_period
from demurly.domain.promises import promise_payment, promise_summary
from demurly.specs.enums import ChargeKind, PaymentMethod
from demurly.store.db import Database


def _invoice(db: Database, world: World) -> str:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    created = create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    return str(created.invoice["number"])


def test_paying_the_invoice_keeps_the_promise(db: Database, world: World) -> None:
    """A promise left standing after the money arrives sends the next chase to somebody who paid."""
    number = _invoice(db, world)
    promise = promise_payment(
        db, actor="credit-control", invoice_number=number, promised_on="2026-02-10", amount="30.00"
    )
    result = record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-08",
        amount="30.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="REF-PK1",
    )
    assert int(promise["id"]) in result["promises_kept"]
    summary = promise_summary(db, as_of="2026-02-20")
    assert summary["standing"] == []
    assert summary["kept"] == 1


def test_paying_part_of_the_invoice_leaves_the_promise_standing(db: Database, world: World) -> None:
    """Money that paid part of a bill answered part of the promise, not all of it."""
    number = _invoice(db, world)
    promise_payment(
        db, actor="credit-control", invoice_number=number, promised_on="2026-02-10", amount="30.00"
    )
    result = record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-08",
        amount="10.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="REF-PK2",
    )
    assert result["promises_kept"] == []
    assert promise_summary(db, as_of="2026-02-20")["standing"]
