"""A credit note says the charge was wrong; a write-off says it stands."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.invoice_adjustments import credit_invoice, write_off_invoice
from demurly.domain.write_off_vs_credit import write_off_vs_credit
from demurly.store.db import Database
from money_helpers import bill


def _billed(db: Database, world: World) -> str:
    ship(db, world)
    return str(bill(db, world)["number"])


def test_both_kinds_land_in_the_same_month(db: Database, world: World) -> None:
    number = _billed(db, world)
    credit_invoice(
        db,
        actor="billing",
        number=number,
        issued_on="2026-02-03",
        amount="4.00",
        reason="rate keyed wrong",
    )
    payload = write_off_vs_credit(db)
    assert payload["count"] == 1
    entry = payload["months"][0]
    assert entry["month"] == "2026-02"
    assert entry["credit_notes"] == 1
    assert entry["credited"] == "4.00"
    assert entry["written_share"] == 0.0


def test_a_write_off_moves_the_written_share(db: Database, world: World) -> None:
    number = _billed(db, world)
    credit_invoice(
        db,
        actor="billing",
        number=number,
        issued_on="2026-02-03",
        amount="4.00",
        reason="rate keyed wrong",
    )
    write_off_invoice(
        db,
        actor="desk",
        number=number,
        written_on="2026-02-04",
        amount="4.00",
        reason="customer gone",
    )
    payload = write_off_vs_credit(db)
    entry = payload["months"][0]
    assert entry["write_offs"] == 1
    assert entry["written_off"] == "4.00"
    assert entry["written_share"] == 50.0
    assert payload["written_off"] == "4.00"
