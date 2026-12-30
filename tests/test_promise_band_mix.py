"""A promise taken for the day and one taken a month out are different customers."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.promise_band_mix import broken_band_mix
from demurly.domain.promises import break_promise, promise_payment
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


def _broken(db: Database, world: World, *, promised_on: str, taken_at: str = "2026-01-20") -> None:
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=_number(db, world),
        promised_on=promised_on,
        amount="10.00",
    )
    db.connection.execute(
        "UPDATE payment_promises SET created_at = ? WHERE id = ?",
        (f"{taken_at}T09:00:00+00:00", int(promise["id"])),
    )
    db.connection.commit()
    break_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        broken_on="2026-02-20",
        reason="waiting on the shipper",
    )


def test_a_promise_for_the_next_month_lands_in_the_long_band(db: Database, world: World) -> None:
    """The bands say what kind of promise the desk accepts."""
    _broken(db, world, promised_on="2026-02-05")
    payload = broken_band_mix(db)
    assert payload["count"] == 1
    entry = payload["breaks"][0]
    assert entry["days_asked"] == 16
    assert entry["band"] == "8-30 days"
    assert payload["longest_days"] == 16


def test_the_month_view_carries_the_breaks(db: Database, world: World) -> None:
    _broken(db, world, promised_on="2026-02-05")
    payload = broken_band_mix(db)
    assert payload["by_month"][0]["month"] == "2026-02"
    assert payload["by_month"][0]["promises"] == 1
    assert payload["amount"] == "10.00"
