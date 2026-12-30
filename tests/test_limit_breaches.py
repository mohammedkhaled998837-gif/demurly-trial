"""An invoice outside the limit is a decision somebody took without noticing."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.invoices import create_invoice
from demurly.domain.limit_breaches import limit_breaches
from demurly.domain.limit_changes import change_limit
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _billed(db: Database, world: World, *, issued_on: str = "2026-01-24") -> dict:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    return create_invoice(
        db, actor="desk", customer_code=world.customer, issued_on=issued_on
    ).invoice


def _limit(db: Database, world: World, *, amount: str) -> None:
    change_limit(
        db,
        actor="credit-control",
        customer_code=world.customer,
        amount=amount,
        reason="the limit the desk agreed",
    )


def test_an_invoice_inside_the_limit_is_not_a_breach(db: Database, world: World) -> None:
    _limit(db, world, amount="1000.00")
    _billed(db, world)
    assert limit_breaches(db)["count"] == 0


def test_a_lowered_limit_puts_the_old_invoices_outside_it(db: Database, world: World) -> None:
    """The limit moved after the bill, and the bill is what the balance is made of."""
    _limit(db, world, amount="1000.00")
    _billed(db, world)
    _limit(db, world, amount="10.00")
    payload = limit_breaches(db)
    assert payload["count"] == 1
    entry = payload["breaches"][0]
    assert entry["customer"] == world.customer
    assert entry["limit"] == "10.00"
    assert entry["balance_cents"] > entry["limit_cents"]
    assert payload["worst_over_cents"] == entry["over_cents"]


def test_an_account_with_no_limit_is_left_alone(db: Database, world: World) -> None:
    _billed(db, world)
    assert limit_breaches(db)["count"] == 0
