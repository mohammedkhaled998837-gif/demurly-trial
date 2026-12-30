"""One reason holding most accounts is a policy doing a conversation job."""

from __future__ import annotations

from conftest import World
from demurly.domain.credit_holds import place_credit_hold, release_credit_hold
from demurly.domain.hold_reasons import hold_reasons
from demurly.store.db import Database


def test_a_standing_hold_is_counted_apart_from_the_released_ones(
    db: Database, world: World
) -> None:
    place_credit_hold(
        db,
        actor="credit",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-02-01",
    )
    payload = hold_reasons(db)
    assert payload["count"] == 1
    assert payload["holds"] == 1
    assert payload["standing"] == 1
    entry = payload["reasons"][0]
    assert entry["reason"] == "over limit"
    assert entry["released"] == 0
    assert entry["average_days"] == 0.0


def test_a_released_hold_carries_its_days(db: Database, world: World) -> None:
    place_credit_hold(
        db,
        actor="credit",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-02-01",
    )
    release_credit_hold(
        db,
        actor="credit",
        customer_code=world.customer,
        released_on="2026-02-11",
        reason="paid up",
    )
    payload = hold_reasons(db)
    entry = payload["reasons"][0]
    assert entry["released"] == 1
    assert entry["average_days"] == 10.0
    assert payload["standing"] == 0
