"""A third of the book on sixty days is a decision nobody revisited."""

from __future__ import annotations

from conftest import World
from demurly.domain.invoice_terms_mix import invoice_terms_mix
from demurly.domain.registry import register_customer
from demurly.store import billing, organisation
from demurly.store.db import Database
from money_helpers import invoice


def _account(db: Database, *, code: str, terms: int) -> None:
    register_customer(
        db, actor="desk", code=code, name=f"{code} Shipping", payment_terms_days=terms
    )


def _bill(db: Database, *, code: str, number: str, cents: int) -> None:
    customer = organisation.get_customer(db.connection, code)
    with db.transaction() as conn:
        billing.create_invoice(
            conn,
            number=number,
            customer_id=int(customer["id"]),
            issued_on="2026-01-05",
            due_on="2026-02-01",
            subtotal_cents=cents,
            discount_cents=0,
            vat_cents=0,
            total_cents=cents,
        )


def test_the_default_terms_land_in_their_band(db: Database, world: World) -> None:
    invoice(db, world, number="INV-1", total="100.00", due_on="2026-02-01")
    payload = invoice_terms_mix(db)
    assert payload["accounts"] >= 1
    assert payload["amount"] == "100.00"
    filled = [row for row in payload["bands"] if row["invoices"] > 0]
    assert len(filled) == 1
    assert filled[0]["amount"] == "100.00"


def test_a_long_dated_account_is_its_own_band(db: Database, world: World) -> None:
    _account(db, code="SLOW", terms=60)
    _bill(db, code="SLOW", number="INV-9", cents=20000)
    payload = invoice_terms_mix(db)
    by_band = {row["band"]: row for row in payload["bands"]}
    assert by_band["up to 60 days"]["invoices"] == 1
    assert by_band["up to 60 days"]["amount"] == "200.00"
    assert by_band["up to 60 days"]["share"] == 100.0
