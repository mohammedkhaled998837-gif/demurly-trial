"""Many small bills and a few large ones need different desks."""

from __future__ import annotations

from conftest import World
from demurly.domain.invoice_size_mix import invoice_size_mix
from demurly.store.db import Database
from money_helpers import invoice


def test_a_small_bill_lands_in_its_band(db: Database, world: World) -> None:
    invoice(db, world, number="INV-1", total="50.00", due_on="2026-02-01")
    payload = invoice_size_mix(db)
    assert payload["invoices"] == 1
    assert payload["amount"] == "50.00"
    assert payload["average"] == "50.00"
    band = payload["bands"][0]
    assert band["band"] == "under 100"
    assert band["invoices"] == 1
    assert band["share"] == 100.0


def test_the_bands_add_up_to_the_book(db: Database, world: World) -> None:
    invoice(db, world, number="INV-1", total="50.00", due_on="2026-02-01")
    invoice(db, world, number="INV-2", total="200.00", due_on="2026-02-01")
    invoice(db, world, number="INV-3", total="1500.00", due_on="2026-02-01")
    payload = invoice_size_mix(db)
    assert payload["invoices"] == 3
    assert payload["amount"] == "1750.00"
    counts = {row["band"]: row["invoices"] for row in payload["bands"]}
    assert counts["under 100"] == 1
    assert counts["100 to 499"] == 1
    assert counts["500 to 999"] == 0
    assert counts["1000 and up"] == 1
    assert sum(row["share"] for row in payload["bands"]) == 100.0
