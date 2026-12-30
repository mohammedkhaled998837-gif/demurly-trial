"""A promise for next quarter is the desk carrying the money without saying so."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.far_out_promises import far_out_promises
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.promises import promise_payment
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database

_SHIPPED: set[str] = set()
_NUMBER: dict[int, str] = {}


def _number(db: Database, world: World) -> str:
    if str(db.path) not in _SHIPPED:
        ship(db, world)
        compute_period(
            db,
            actor="desk",
            container_number=world.container,
            booking_code=world.booking,
            kind=ChargeKind.DEMURRAGE,
        )
        created = create_invoice(
            db, actor="desk", customer_code=world.customer, issued_on="2026-01-24"
        )
        _SHIPPED.add(str(db.path))
        _NUMBER[str(db.path)] = str(created.invoice["number"])
    return _NUMBER[str(db.path)]


def _promise(db: Database, world: World, *, promised_on: str) -> None:
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=_number(db, world),
        promised_on=promised_on,
        amount="10.00",
    )


def test_a_promise_inside_the_patience_is_left_alone(db: Database, world: World) -> None:
    _promise(db, world, promised_on="2026-02-05")
    assert far_out_promises(db, as_of="2026-01-26", days=90)["count"] == 0


def test_a_promise_next_quarter_is_named(db: Database, world: World) -> None:
    _promise(db, world, promised_on="2026-06-30")
    payload = far_out_promises(db, as_of="2026-01-26", days=90)
    assert payload["count"] == 1
    entry = payload["promises"][0]
    assert entry["customer"] == world.customer
    assert entry["days_ahead"] == 155
    assert payload["furthest_days"] == 155
    assert payload["amount"] == "10.00"
