"""Small notes are rates keyed wrong; large ones are arguments lost."""

from __future__ import annotations

from conftest import World
from demurly.domain.credit_note_size_mix import credit_note_size_mix
from demurly.domain.invoice_adjustments import credit_invoice, reverse_credit_note
from demurly.store.db import Database
from money_helpers import invoice


def _bill(db: Database, world: World) -> str:
    invoice(db, world, number="INV-1", total="200.00", due_on="2026-02-01")
    return "INV-1"


def _note(db: Database, *, number: str, amount: str, on: str = "2026-01-08") -> dict:
    return credit_invoice(
        db,
        actor="billing",
        number=number,
        issued_on=on,
        amount=amount,
        reason="rate keyed wrong",
    )


def test_a_small_note_lands_in_the_first_band(db: Database, world: World) -> None:
    number = _bill(db, world)
    _note(db, number=number, amount="5.00")
    payload = credit_note_size_mix(db)
    assert payload["notes"] == 1
    assert payload["amount"] == "5.00"
    assert payload["average"] == "5.00"
    assert payload["bands"][0]["band"] == "under 10"
    assert payload["bands"][0]["share"] == 100.0


def test_a_large_note_takes_the_top_band(db: Database, world: World) -> None:
    number = _bill(db, world)
    _note(db, number=number, amount="150.00")
    payload = credit_note_size_mix(db)
    by_band = {row["band"]: row for row in payload["bands"]}
    assert by_band["100 to 499"]["notes"] == 1
    assert by_band["100 to 499"]["share"] == 100.0


def test_a_reversed_note_is_left_out(db: Database, world: World) -> None:
    number = _bill(db, world)
    note = _note(db, number=number, amount="5.00")
    reverse_credit_note(
        db,
        actor="manager",
        number=number,
        reversed_on="2026-01-09",
        reason="keyed twice",
    )
    payload = credit_note_size_mix(db)
    assert payload["notes"] == 0
    assert payload["amount"] == "0.00"
    assert note
