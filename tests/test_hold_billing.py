"""An invoice raised during a credit hold is two records disagreeing."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.credit_holds import place_credit_hold, release_credit_hold
from demurly.domain.hold_billing import hold_billing
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _billed(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")


def test_an_invoice_inside_a_backdated_hold_is_named(db: Database, world: World) -> None:
    """The hold was written down afterwards, and it says the bill should not exist."""
    _billed(db, world)
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-01-20",
    )
    payload = hold_billing(db)
    assert payload["count"] == 1
    entry = payload["breaches"][0]
    assert entry["customer"] == world.customer
    assert entry["held_from"] == "2026-01-20"
    assert entry["still_held"] is True
    assert payload["still_held"] == 1


def test_an_invoice_before_the_hold_is_left_alone(db: Database, world: World) -> None:
    _billed(db, world)
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-01-30",
    )
    assert hold_billing(db)["count"] == 0


def test_a_released_hold_still_names_what_was_billed_under_it(db: Database, world: World) -> None:
    """The hold was lifted later, and the invoice raised under it is still on the record."""
    _billed(db, world)
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-01-20",
    )
    release_credit_hold(
        db,
        actor="supervisor",
        customer_code=world.customer,
        released_on="2026-02-01",
        reason="paid down",
    )
    payload = hold_billing(db)
    assert payload["count"] == 1
    assert payload["breaches"][0]["held_to"] == "2026-02-01"
    assert payload["still_held"] == 0
