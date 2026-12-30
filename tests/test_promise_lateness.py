"""A customer who pays a fortnight late every time is not one who pays on the day."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.promise_lateness import promise_lateness
from demurly.domain.promises import keep_promise, promise_payment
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


def _kept(db: Database, world: World, *, kept_on: str) -> None:
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=_number(db, world),
        promised_on="2026-02-05",
        amount="10.00",
    )
    keep_promise(
        db,
        actor="cashier",
        promise_id=int(promise["id"]),
        kept_on=kept_on,
    )


def test_a_promise_kept_on_the_day_is_in_the_first_band(db: Database, world: World) -> None:
    _kept(db, world, kept_on="2026-02-05")
    payload = promise_lateness(db)
    assert payload["count"] == 1
    assert payload["bands"][0]["promises"] == 1
    assert payload["late"] == 0
    assert payload["late_share"] == 0.0


def test_a_promise_kept_late_is_counted_in_its_band(db: Database, world: World) -> None:
    _kept(db, world, kept_on="2026-02-12")
    payload = promise_lateness(db)
    assert payload["late"] == 1
    assert payload["late_share"] == 100.0
    assert payload["average_late_days"] == 7.0
    assert payload["by_customer"][0]["worst_days"] == 7


def test_the_kept_promises_are_read_month_by_month(db: Database, world: World) -> None:
    """A month of late arrivals should stand against the months that held."""
    _kept(db, world, kept_on="2026-02-12")
    payload = promise_lateness(db)
    month = payload["by_month"][0]
    assert month["month"] == "2026-02"
    assert month["kept"] == 1
    assert month["late"] == 1
    assert month["late_share"] == 100.0
    assert main(["--db", str(db.path), "report", "promise-lateness", "--by-month"]) == 0
