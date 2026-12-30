"""The tax is not the desk's money and never was."""

from __future__ import annotations

from conftest import World
from demurly.domain.invoice_vat_mix import invoice_vat_mix
from demurly.store.db import Database
from money_helpers import invoice


def test_a_bill_with_tax_splits_into_charge_and_tax(db: Database, world: World) -> None:
    invoice(db, world, number="INV-1", total="114.00", due_on="2026-02-01", vat_cents=1400)
    payload = invoice_vat_mix(db)
    assert payload["count"] == 1
    entry = payload["months"][0]
    assert entry["net"] == "100.00"
    assert entry["tax"] == "14.00"
    assert entry["total"] == "114.00"
    assert entry["tax_share"] == round(100.0 * 1400 / 11400, 1)
    assert payload["tax"] == "14.00"


def test_a_bill_with_no_tax_carries_no_share(db: Database, world: World) -> None:
    invoice(db, world, number="INV-1", total="50.00", due_on="2026-02-01")
    payload = invoice_vat_mix(db)
    assert payload["months"][0]["tax"] == "0.00"
    assert payload["tax_share"] == 0.0
    assert payload["net"] == "50.00"
