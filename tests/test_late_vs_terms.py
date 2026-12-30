"""Outstanding money measured against each account's own terms."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.receivables import late_against_terms
from demurly.domain.registry import update_customer_terms
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _bill(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")


def test_a_slow_payer_on_short_terms_reads_differently(db: Database, world: World) -> None:
    """Forty days late is alarming on thirty day terms and ordinary on sixty."""
    _bill(db, world)
    payload = late_against_terms(db, as_of="2026-04-30")
    account = payload["accounts"][0]
    assert account["oldest_days_late"] > 30
    assert account["days_over_terms"] > 0
    assert payload["over_terms"] == 1


def test_an_account_with_long_terms_is_inside_them(db: Database, world: World) -> None:
    _bill(db, world)
    update_customer_terms(db, actor="credit-control", code=world.customer, payment_terms_days=180)
    payload = late_against_terms(db, as_of="2026-04-30")
    assert payload["accounts"][0]["terms_days"] == 180
    assert payload["accounts"][0]["days_over_terms"] == 0
    assert payload["accounts"][0]["reading"] == "within its terms"


def test_the_lateness_can_be_read_per_trade(db: Database, world: World) -> None:
    """A segment trading on terms it cannot meet shows up as a segment."""
    from demurly.domain.registry import update_customer_terms

    _bill(db, world)
    update_customer_terms(db, actor="credit-control", code=world.customer, segment="traders")
    payload = late_against_terms(db, as_of="2026-04-30")
    segment = payload["by_segment"][0]
    assert segment["segment"] == "TRADERS"
    assert segment["accounts"] == 1
    assert segment["worst_days"] > 0
