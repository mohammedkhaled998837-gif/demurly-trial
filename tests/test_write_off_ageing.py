"""A write-off at ninety days is policy; at thirty it is giving up early."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.invoice_adjustments import reverse_write_off, write_off_invoice
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.write_off_ageing import write_off_ageing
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


def _written_off(db: Database, world: World, *, on: str = "2026-06-01") -> None:
    write_off_invoice(
        db,
        actor="supervisor",
        number=_number(db, world),
        written_on=on,
        amount="10.00",
        reason="gone quiet",
    )


def test_a_write_off_carries_the_age_of_the_bill(db: Database, world: World) -> None:
    _written_off(db, world)
    payload = write_off_ageing(db)
    assert payload["count"] == 1
    entry = payload["write_offs"][0]
    assert entry["days_old"] == 128
    assert entry["band"] == "91-180"
    assert payload["amount"] == "10.00"
    assert payload["early_share"] == 0.0


def test_an_early_write_off_is_counted_as_early(db: Database, world: World) -> None:
    """The same money given up at thirty days is a desk that stopped trying."""
    _written_off(db, world, on="2026-02-10")
    payload = write_off_ageing(db)
    entry = payload["write_offs"][0]
    assert entry["days_old"] == 17
    assert entry["band"] == "0-90"
    assert payload["early_share"] == 100.0


def test_a_reversed_write_off_was_never_given_up(db: Database, world: World) -> None:
    _written_off(db, world)
    reverse_write_off(
        db,
        actor="desk",
        number=_number(db, world),
        reversed_on="2026-06-02",
        reason="paid after all",
    )
    assert write_off_ageing(db)["count"] == 0


def test_the_write_offs_are_read_month_by_month(db: Database, world: World) -> None:
    """A month where the desk gave up early stands against the months that waited."""
    _written_off(db, world, on="2026-02-10")
    payload = write_off_ageing(db)
    month = payload["by_month"][0]
    assert month["month"] == "2026-02"
    assert month["write_offs"] == 1
    assert month["average_days"] == 17.0
    assert main(["--db", str(db.path), "report", "write-off-ageing", "--by-month"]) == 0
