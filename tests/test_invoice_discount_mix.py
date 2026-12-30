"""A discount is a term agreed once and applied ever since."""

from __future__ import annotations

from conftest import World
from demurly.domain.invoice_discount_mix import invoice_discount_mix
from demurly.store import billing, organisation
from demurly.store.db import Database
from money_helpers import invoice


def _discounted(db: Database, *, code: str, number: str, subtotal: int, discount: int) -> None:
    customer = organisation.get_customer(db.connection, code)
    with db.transaction() as conn:
        billing.create_invoice(
            conn,
            number=number,
            customer_id=int(customer["id"]),
            issued_on="2026-01-05",
            due_on="2026-02-01",
            subtotal_cents=subtotal,
            discount_cents=discount,
            vat_cents=0,
            total_cents=subtotal - discount,
        )


def test_a_bill_with_no_discount_carries_no_share(db: Database, world: World) -> None:
    invoice(db, world, number="INV-1", total="100.00", due_on="2026-02-01")
    payload = invoice_discount_mix(db)
    assert payload["count"] == 1
    assert payload["with_discount"] == 0
    assert payload["discount"] == "0.00"
    assert payload["accounts"][0]["discount_share"] == 0.0


def test_a_discounted_bill_shows_its_share(db: Database, world: World) -> None:
    _discounted(db, code=world.customer, number="INV-2", subtotal=10000, discount=1000)
    payload = invoice_discount_mix(db)
    assert payload["with_discount"] == 1
    assert payload["discount"] == "10.00"
    entry = payload["accounts"][0]
    assert entry["customer"] == world.customer
    assert entry["subtotal"] == "100.00"
    assert entry["discount_share"] == 10.0
    assert payload["discount_share"] == 10.0
