"""The state is today's, not the month's."""

from __future__ import annotations

from conftest import World
from demurly.domain.invoice_status_mix import invoice_status_mix
from demurly.store.db import Database
from money_helpers import invoice


def test_a_live_bill_carries_its_state(db: Database, world: World) -> None:
    invoice(db, world, number="INV-1", total="50.00", due_on="2026-02-01")
    payload = invoice_status_mix(db)
    assert payload["invoices"] == 1
    assert payload["amount"] == "50.00"
    assert payload["months"]
    assert len(payload["summary"]) == 1
    assert payload["summary"][0]["share"] == 100.0
    assert payload["rows"][0]["month"] == payload["months"][0]


def test_a_second_month_gets_its_own_rows(db: Database, world: World) -> None:
    invoice(db, world, number="INV-1", total="50.00", due_on="2026-02-01")
    invoice(db, world, number="INV-2", total="30.00", due_on="2026-03-01", issued_on="2026-02-05")
    payload = invoice_status_mix(db)
    assert payload["invoices"] == 2
    assert payload["amount"] == "80.00"
    assert len(payload["months"]) == 2
    assert len(payload["rows"]) == 2
