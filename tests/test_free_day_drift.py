"""The free time the desk gave away beyond what the tariff says."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.bookings import adjust_free_days
from demurly.domain.free_day_drift import free_day_drift
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _grant(db: Database, world: World, *, days: int, reason: str) -> None:
    adjust_free_days(
        db,
        actor="desk",
        code=world.booking,
        kind=ChargeKind.DEMURRAGE,
        days=days,
        reason=reason,
    )


def test_a_grant_is_counted_with_its_reason(db: Database, world: World) -> None:
    _grant(db, world, days=2, reason="carrier late with the release")
    payload = free_day_drift(db)
    assert payload["count"] == 1
    assert payload["days"] == 2
    assert payload["by_reason"][0]["reason"] == "carrier late with the release"


def test_the_days_carry_the_money_they_would_have_earned(db: Database, world: World) -> None:
    """A day given away on a priced clock is money, and the report says how much."""
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    _grant(db, world, days=3, reason="good customer")
    payload = free_day_drift(db)
    row = payload["adjustments"][0]
    assert row["rate_cents"] > 0
    assert row["value_cents"] == row["rate_cents"] * 3
    assert payload["value_cents"] > 0


def test_an_unpriced_grant_is_counted_and_left_at_zero(db: Database, world: World) -> None:
    """A clock nobody priced has no rate, and pricing it from a guess would be a lie."""
    _grant(db, world, days=1, reason="goodwill")
    payload = free_day_drift(db)
    assert payload["days"] == 1
    assert payload["value_cents"] == 0


def test_the_carrier_rollup_counts_the_bookings(db: Database, world: World) -> None:
    _grant(db, world, days=2, reason="good customer")
    _grant(db, world, days=1, reason="good customer")
    carrier = free_day_drift(db)["by_carrier"][0]
    assert carrier["carrier"] == world.carrier
    assert carrier["adjustments"] == 2
    assert carrier["days"] == 3
    assert carrier["bookings"] == 1


def test_the_grants_can_be_read_per_account(db: Database, world: World) -> None:
    """A customer who is always granted a day is a customer priced wrong."""
    _grant(db, world, days=2, reason="good customer")
    payload = free_day_drift(db)
    account = payload["by_customer"][0]
    assert account["customer"] == world.customer
    assert account["days"] == 2


def test_the_grants_are_read_month_by_month(db: Database, world: World) -> None:
    """A month of loose granting should show against the months that held the tariff."""
    _grant(db, world, days=2, reason="carrier late with the release")
    payload = free_day_drift(db)
    month = payload["by_month"][0]
    assert month["adjustments"] == 1
    assert month["days"] == payload["days"]
    assert main(["--db", str(db.path), "report", "free-day-drift", "--by-month"]) == 0


def test_the_grants_are_read_by_who_made_them(db: Database, world: World) -> None:
    """A tariff that holds for one clerk and bends for another is a training problem."""
    _grant(db, world, days=2, reason="carrier late with the release")
    payload = free_day_drift(db)
    entry = payload["by_recorder"][0]
    assert entry["granted_by"] == "desk"
    assert entry["adjustments"] == 1
    assert entry["days"] == 2
    assert main(["--db", str(db.path), "report", "free-day-drift", "--by-recorder"]) == 0
