"""A bill due earlier than the terms say is a customer chased too soon."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.registry import update_customer_terms
from demurly.domain.terms_mismatch import terms_mismatch
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _bill(db: Database, world: World, *, terms: int, issued_on: str = "2026-01-24") -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    update_customer_terms(db, actor="setup", code=world.customer, payment_terms_days=terms)
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on=issued_on)


def test_a_bill_on_its_terms_is_left_alone(db: Database, world: World) -> None:
    _bill(db, world, terms=30)
    assert terms_mismatch(db)["count"] == 0


def test_only_a_change_to_the_billed_due_date_is_a_mismatch(db: Database, world: World) -> None:
    """The terms moved after the bill, and the bill still carries the old promise."""
    _bill(db, world, terms=30)
    update_customer_terms(db, actor="setup", code=world.customer, payment_terms_days=45)
    payload = terms_mismatch(db)
    assert payload["count"] == 0
    db.connection.execute("UPDATE invoices SET due_on='2026-02-08'")
    payload = terms_mismatch(db)
    assert payload["count"] == 1
    entry = payload["invoices"][0]
    assert entry["customer"] == world.customer
    assert entry["gap_days"] == -15
    assert entry["direction"] == "earlier"
    assert payload["earlier"] == 1


def test_an_account_with_no_terms_is_left_alone(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    assert terms_mismatch(db)["count"] == 0
