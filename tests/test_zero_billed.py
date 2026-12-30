"""A clock with billable days and no money is a tariff missing its tier."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.period_admin import compute_period
from demurly.domain.zero_billed import zero_billed
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _period(db: Database, world: World) -> int:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    return int(period["id"])


def test_a_priced_period_is_left_alone(db: Database, world: World) -> None:
    _period(db, world)
    assert zero_billed(db)["count"] == 0


def test_a_period_with_billable_days_and_no_money_is_named(db: Database, world: World) -> None:
    """The clock ran, the free days passed, and the bill says the wait was free."""
    period_id = _period(db, world)
    db.connection.execute("UPDATE charge_periods SET amount_cents = 0 WHERE id = ?", (period_id,))
    db.connection.commit()
    payload = zero_billed(db)
    assert payload["count"] == 1
    entry = payload["periods"][0]
    assert entry["period"] == period_id
    assert entry["billable_days"] > 0
    assert entry["amount"] == "0.00"
    assert payload["days"] == entry["billable_days"]


def test_a_free_period_is_not_a_gap(db: Database, world: World) -> None:
    """Inside the free days there is nothing to bill, so nothing is missing."""
    period_id = _period(db, world)
    db.connection.execute(
        "UPDATE charge_periods SET amount_cents = 0, billable_days = 0 WHERE id = ?", (period_id,)
    )
    db.connection.commit()
    assert zero_billed(db)["count"] == 0
