"""A window of thirty days that customers use in three could be shorter."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.claim_window_usage import claim_window_usage
from demurly.domain.disputes import open_dispute
from demurly.domain.period_admin import compute_period
from demurly.domain.registry import update_customer_terms
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _disputed(db: Database, world: World, *, opened_on: str, window: int = 30) -> None:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    update_customer_terms(db, actor="setup", code=world.customer, claim_window_days=window)
    open_dispute(
        db,
        actor="desk",
        period_id=int(period["id"]),
        opened_on=opened_on,
        reason="carrier delay in releasing the delivery order",
    )


def test_a_quick_claim_lands_in_the_first_band(db: Database, world: World) -> None:
    _disputed(db, world, opened_on="2026-01-28")
    payload = claim_window_usage(db)
    assert payload["count"] == 1
    entry = payload["claims"][0]
    assert entry["days_used"] == 16
    assert entry["band"] == "15-30"
    assert entry["window_days"] == 30


def test_the_share_of_the_window_used_is_counted(db: Database, world: World) -> None:
    _disputed(db, world, opened_on="2026-01-28")
    payload = claim_window_usage(db)
    assert payload["window_used_share"] == 53.3
    assert payload["average_days_used"] == 16.0
