"""A credit note is money the desk decided not to collect."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.credit_note_reasons import credit_note_reasons
from demurly.domain.invoice_adjustments import credit_invoice, reverse_credit_note
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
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


def _note(db: Database, world: World, *, amount: str = "10.00", reason: str = "goodwill") -> dict:
    return credit_invoice(
        db,
        actor="desk",
        number=_number(db, world),
        issued_on="2026-01-26",
        amount=amount,
        reason=reason,
    )


def test_a_note_is_counted_with_its_reason(db: Database, world: World) -> None:
    _note(db, world)
    payload = credit_note_reasons(db)
    assert payload["count"] == 1
    entry = payload["reasons"][0]
    assert entry["reason"] == "goodwill"
    assert entry["notes"] == 1
    assert entry["amount"] == "10.00"


def test_a_reversed_note_was_never_really_given(db: Database, world: World) -> None:
    _note(db, world, reason="keyed twice")
    reverse_credit_note(
        db,
        actor="desk",
        number=_number(db, world),
        reversed_on="2026-01-27",
        reason="keyed twice",
    )
    payload = credit_note_reasons(db)
    assert payload["count"] == 0
    assert payload["amount"] == "0.00"


def test_the_same_reason_twice_is_one_finding(db: Database, world: World) -> None:
    _note(db, world, amount="5.00", reason="Goodwill")
    _note(db, world, amount="5.00", reason="goodwill ")
    payload = credit_note_reasons(db)
    assert len(payload["reasons"]) == 1
    assert payload["reasons"][0]["notes"] == 2
    assert payload["by_actor"][0]["issued_by"] == "desk"


def test_the_notes_are_read_month_by_month(db: Database, world: World) -> None:
    """A month of giving money back stands against the months that held."""
    _note(db, world)
    payload = credit_note_reasons(db)
    month = payload["by_month"][0]
    assert month["month"] == "2026-01"
    assert month["notes"] == 1
    assert month["amount"] == "10.00"
    assert main(["--db", str(db.path), "report", "credit-note-reasons", "--by-month"]) == 0
