"""How few accounts carry the book."""

from __future__ import annotations

from conftest import World
from demurly.domain.registry import register_customer
from demurly.domain.revenue_concentration import revenue_concentration
from demurly.store import billing, organisation
from demurly.store.db import Database
from money_helpers import invoice


def _customer(db: Database, code: str) -> None:
    register_customer(db, actor="desk", code=code, name=f"{code} Shipping")


def _bare(db: Database, *, code: str, number: str, cents: int) -> None:
    """A bill for a second account, without a clock behind it."""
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


def test_the_largest_account_leads_with_its_share(db: Database, world: World) -> None:
    _customer(db, "BETA")
    invoice(db, world, number="INV-1", total="75.00", due_on="2026-02-01")
    _bare(db, code="BETA", number="INV-2", cents=2500)
    payload = revenue_concentration(db)
    assert payload["count"] == 2
    assert payload["amount"] == "100.00"
    lead = payload["accounts"][0]
    assert lead["customer"] == world.customer
    assert lead["share"] == 75.0
    assert lead["running_share"] == 75.0
    assert payload["accounts"][1]["running_share"] == 100.0


def test_one_account_can_carry_four_fifths_alone(db: Database, world: World) -> None:
    _customer(db, "BETA")
    invoice(db, world, number="INV-1", total="90.00", due_on="2026-02-01")
    _bare(db, code="BETA", number="INV-2", cents=1000)
    payload = revenue_concentration(db, top=1)
    assert payload["accounts_for_four_fifths"] == 1
    assert len(payload["top"]) == 1
