"""A stop standing a quarter is an account nobody has looked at."""

from __future__ import annotations

from conftest import World
from demurly.domain.credit_holds import place_credit_hold, release_credit_hold
from demurly.domain.hold_ageing import hold_ageing
from demurly.store.db import Database


def test_a_stop_carries_the_days_it_has_stood(db: Database, world: World) -> None:
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-02-01",
    )
    payload = hold_ageing(db, as_of="2026-02-11")
    assert payload["count"] == 1
    entry = payload["holds"][0]
    assert entry["customer"] == world.customer
    assert entry["days_standing"] == 10
    assert entry["band"] == "8-30"
    assert payload["oldest_days"] == 10


def test_a_long_stop_lands_in_the_last_band(db: Database, world: World) -> None:
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2025-10-01",
    )
    payload = hold_ageing(db, as_of="2026-02-11")
    bands = {row["band"]: row["holds"] for row in payload["bands"]}
    assert bands["90+"] == 1
    assert payload["by_recorder"][0]["placed_by"] == "credit-control"


def test_a_released_stop_leaves_the_list(db: Database, world: World) -> None:
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-02-01",
    )
    release_credit_hold(
        db, actor="supervisor", customer_code=world.customer, released_on="2026-02-03"
    )
    assert hold_ageing(db, as_of="2026-02-11")["count"] == 0
