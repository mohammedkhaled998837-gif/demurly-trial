"""Ledger set-ups two money test modules both need.

A bill built from a real clock, a bare invoice for the money rules alone, and
what an interest run charged for one source invoice.
"""

from __future__ import annotations

from conftest import World
from demurly.domain.invoices import create_invoice
from demurly.domain.money import cents_of
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store import billing, organisation
from demurly.store.db import Database


def bill(db: Database, world: World, issued_on: str = "2026-01-24") -> dict:
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    return create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on=issued_on
    ).invoice


def invoice(
    db: Database,
    world: World,
    *,
    number: str,
    total: str,
    due_on: str,
    issued_on: str = "2026-01-05",
    vat_cents: int = 0,
) -> int:
    """A bare invoice, for tests that only care about the money rules."""
    customer = organisation.get_customer(db.connection, world.customer)
    cents = cents_of(total)
    with db.transaction() as conn:
        invoice_id = billing.create_invoice(
            conn,
            number=number,
            customer_id=int(customer["id"]),
            issued_on=issued_on,
            due_on=due_on,
            subtotal_cents=cents - vat_cents,
            discount_cents=0,
            vat_cents=vat_cents,
            total_cents=cents,
        )
        billing.insert_line(
            conn,
            invoice_id=invoice_id,
            period_id=None,
            description="charges",
            quantity_days=1,
            unit_cents=cents - vat_cents,
            amount_cents=cents - vat_cents,
        )
    return invoice_id


def interest_billed(db: Database, raised: dict, invoice_number: str) -> int:
    """What an interest run charged for one source invoice."""
    total = 0
    for item in raised["invoices"]:
        invoice = billing.get_invoice(db.connection, str(item["number"]))
        for line in billing.lines_for_invoice(db.connection, int(invoice["id"])):
            if str(line["description"]).startswith(f"Interest on {invoice_number} "):
                total += int(line["amount_cents"])
    return total
