"""A low kept share is a date agreed too optimistically."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.promise_takers import promise_takers
from demurly.domain.promises import break_promise, keep_promise, promise_payment
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database

_SHIPPED: set[str] = set()
_NUMBER: dict[str, str] = {}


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


def _promise(db: Database, world: World, *, by: str = "credit-control") -> int:
    promise = promise_payment(
        db,
        actor=by,
        invoice_number=_number(db, world),
        promised_on="2026-02-05",
        amount="10.00",
    )
    return int(promise["id"])


def test_a_promise_carries_who_took_it(db: Database, world: World) -> None:
    _promise(db, world)
    payload = promise_takers(db)
    assert payload["count"] == 1
    entry = payload["takers"][0]
    assert entry["taken_by"] == "credit-control"
    assert entry["promises"] == 1
    assert entry["open"] == 1
    assert entry["kept_share"] == 0.0


def test_the_kept_share_follows_the_settled_ones(db: Database, world: World) -> None:
    """The share is about the dates, so only the settled promises count in it."""
    first = _promise(db, world)
    keep_promise(db, actor="cashier", promise_id=first, kept_on="2026-02-05")
    second = _promise(db, world)
    break_promise(
        db,
        actor="credit-control",
        promise_id=second,
        broken_on="2026-02-09",
        reason="waiting on the shipper",
    )
    payload = promise_takers(db)
    entry = payload["takers"][0]
    assert entry["kept"] == 1
    assert entry["broken"] == 1
    assert entry["kept_share"] == 50.0
    assert payload["kept_share"] == 50.0
