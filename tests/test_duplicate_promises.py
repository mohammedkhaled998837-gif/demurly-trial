"""Two standing promises on one bill is two dates for one debt."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.duplicate_promises import duplicate_promises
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


def test_one_promise_on_a_bill_is_left_alone(db: Database, world: World) -> None:
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=_number(db, world),
        promised_on="2026-02-05",
        amount="10.00",
    )
    assert duplicate_promises(db)["count"] == 0


def test_a_second_standing_promise_is_named(db: Database, world: World) -> None:
    """A colleague took one by phone while the first was still on the file."""
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=_number(db, world),
        promised_on="2026-02-05",
        amount="10.00",
    )
    promise_payment(
        db,
        actor="supervisor",
        invoice_number=_number(db, world),
        promised_on="2026-02-12",
        amount="10.00",
    )
    payload = duplicate_promises(db)
    assert payload["count"] == 1
    entry = payload["invoices"][0]
    assert entry["invoice"] == _number(db, world)
    assert len(entry["promises"]) == 2
    assert entry["promises"][0]["taken_by"] == "credit-control"
    assert payload["promises"] == 2
