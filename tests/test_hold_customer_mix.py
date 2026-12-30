"""A policy that stops one account four times is not a policy."""

from __future__ import annotations

from conftest import World
from demurly.domain.credit_holds import place_credit_hold, release_credit_hold
from demurly.domain.hold_customer_mix import hold_customer_mix
from demurly.store.db import Database


def test_one_standing_hold_is_one_account(db: Database, world: World) -> None:
    place_credit_hold(
        db,
        actor="credit",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-02-01",
    )
    payload = hold_customer_mix(db)
    assert payload["count"] == 1
    assert payload["holds"] == 1
    assert payload["standing"] == 1
    entry = payload["accounts"][0]
    assert entry["customer"] == world.customer
    assert entry["released"] == 0
    assert entry["last_placed"] == "2026-02-01"


def test_a_released_hold_carries_its_days(db: Database, world: World) -> None:
    place_credit_hold(
        db,
        actor="credit",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-02-01",
    )
    release_credit_hold(
        db, actor="credit", customer_code=world.customer, released_on="2026-02-06", reason="paid up"
    )
    payload = hold_customer_mix(db)
    entry = payload["accounts"][0]
    assert entry["released"] == 1
    assert entry["average_days"] == 5.0
    assert payload["standing"] == 0
