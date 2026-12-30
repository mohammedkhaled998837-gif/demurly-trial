"""Money that arrived after the bill was given up belongs in its own line."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.invoice_adjustments import credit_invoice, write_off_invoice
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.written_off_relief import relief_after_write_off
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


def _written_off(db: Database, world: World) -> None:
    write_off_invoice(
        db,
        actor="supervisor",
        number=_number(db, world),
        written_on="2026-06-01",
        amount="10.00",
        reason="gone quiet",
    )


def test_a_write_off_nothing_came_back_on_is_left_alone(db: Database, world: World) -> None:
    _written_off(db, world)
    assert relief_after_write_off(db)["count"] == 0


def test_a_credit_note_after_the_write_off_is_named(db: Database, world: World) -> None:
    """The money is relieved twice: once by the write-off and once by the note."""
    _written_off(db, world)
    credit_invoice(
        db,
        actor="desk",
        number=_number(db, world),
        issued_on="2026-06-10",
        amount="5.00",
        reason="goodwill after all",
    )
    payload = relief_after_write_off(db)
    assert payload["count"] == 1
    entry = payload["recoveries"][0]
    assert entry["invoice"] == _number(db, world)
    assert entry["credited_after"] == "5.00"
    assert entry["recovered"] == "5.00"
    assert payload["recovered"] == "5.00"
