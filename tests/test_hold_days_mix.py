"""A hold lifted inside the week is a nudge."""

from __future__ import annotations

from conftest import World
from demurly.domain.credit_holds import place_credit_hold, release_credit_hold
from demurly.domain.hold_days_mix import hold_days_mix
from demurly.store.db import Database


def test_a_short_hold_lands_in_the_first_band(db: Database, world: World) -> None:
    place_credit_hold(
        db,
        actor="credit",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-02-01",
    )
    release_credit_hold(
        db, actor="credit", customer_code=world.customer, released_on="2026-02-05", reason="paid up"
    )
    payload = hold_days_mix(db)
    assert payload["holds"] == 1
    assert payload["average_days"] == 4.0
    assert payload["longest_days"] == 4
    assert payload["bands"][0]["band"] == "same week"
    assert payload["bands"][0]["share"] == 100.0


def test_a_standing_hold_is_left_out(db: Database, world: World) -> None:
    place_credit_hold(db, actor="credit", customer_code=world.customer, reason="over limit")
    payload = hold_days_mix(db)
    assert payload["holds"] == 0
    assert payload["average_days"] == 0.0
    assert all(row["holds"] == 0 for row in payload["bands"])
