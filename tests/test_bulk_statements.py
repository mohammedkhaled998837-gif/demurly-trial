"""The month-end statements, for every account that has something to say."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.bulk_statements import bulk_statements
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.registry import register_customer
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


def test_an_account_with_a_balance_gets_a_statement(db: Database, world: World) -> None:
    _bill(db, world)
    payload = bulk_statements(db, as_of="2026-02-10")
    assert payload["count"] == 1
    row = payload["statements"][0]
    assert row["customer"] == world.customer
    assert row["invoices"] == 1
    assert row["outstanding_cents"] > 0
    assert payload["outstanding_cents"] == row["outstanding_cents"]


def test_a_quiet_account_is_left_out(db: Database, world: World) -> None:
    """A statement that says nothing is a letter the customer learns to ignore."""
    register_customer(db, actor="setup", code="QUIET", name="Quiet Trading")
    payload = bulk_statements(db, as_of="2026-02-10")
    assert payload["count"] == 0
    assert bulk_statements(db, as_of="2026-02-10", only_owing=False)["count"] == 2


def test_the_set_says_who_has_no_address(db: Database, world: World) -> None:
    _bill(db, world)
    payload = bulk_statements(db, as_of="2026-02-10")
    assert payload["missing_email"] == 1


def test_the_window_is_carried_through(db: Database, world: World) -> None:
    _bill(db, world)
    payload = bulk_statements(db, as_of="2026-02-10", start_on="2026-01-01", end_on="2026-01-31")
    assert payload["window"] == ["2026-01-01", "2026-01-31"]
    assert payload["count"] == 1
