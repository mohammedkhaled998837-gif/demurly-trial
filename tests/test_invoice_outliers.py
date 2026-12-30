"""A bill three times the usual one gets argued about when it goes out."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.invoice_outliers import invoice_outliers
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def test_a_book_of_one_has_no_outlier(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    assert invoice_outliers(db)["count"] == 0


def test_a_bill_far_above_the_median_is_named(db: Database, world: World) -> None:
    """The desk wants the list before the customer sees the bill."""
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    for number in ("INV-SMALL-2", "INV-BIG-1"):
        db.connection.execute(
            "INSERT INTO invoices (number, customer_id, issued_on, due_on, status, "
            "subtotal_cents, discount_cents, total_cents, created_at) "
            "SELECT ?, customer_id, issued_on, due_on, status, subtotal_cents, "
            "discount_cents, total_cents, created_at FROM invoices WHERE number = "
            "(SELECT MIN(number) FROM invoices)",
            (number,),
        )
    db.connection.execute(
        "UPDATE invoices SET total_cents = 9000, subtotal_cents = 9000 WHERE number = 'INV-BIG-1'"
    )
    db.connection.commit()
    payload = invoice_outliers(db, factor=2.0)
    assert payload["count"] == 1
    entry = payload["invoices"][0]
    assert entry["invoice"] == "INV-BIG-1"
    assert entry["amount"] == "90.00"
    assert entry["times_median"] == 3.0
    assert payload["amount"] == "90.00"
