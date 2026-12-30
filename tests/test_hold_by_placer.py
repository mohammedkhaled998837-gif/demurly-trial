"""A hold one person places and lifts is a formality."""

from __future__ import annotations

from conftest import World
from demurly.domain.credit_holds import place_credit_hold, release_credit_hold
from demurly.domain.hold_by_placer import hold_by_placer
from demurly.store.db import Database


def test_a_standing_hold_counts_for_the_placer(db: Database, world: World) -> None:
    place_credit_hold(db, actor="credit", customer_code=world.customer, reason="over limit")
    payload = hold_by_placer(db)
    assert payload["count"] == 1
    assert payload["holds"] == 1
    assert payload["standing"] == 1
    entry = payload["actors"][0]
    assert entry["actor"] == "credit"
    assert entry["released"] == 0
    assert entry["self_released"] == 0


def test_the_same_person_lifting_it_is_counted(db: Database, world: World) -> None:
    place_credit_hold(db, actor="credit", customer_code=world.customer, reason="over limit")
    release_credit_hold(
        db, actor="credit", customer_code=world.customer, released_on="2026-02-05", reason="paid up"
    )
    payload = hold_by_placer(db)
    assert payload["standing"] == 0
    assert payload["self_released"] == 1
    assert payload["actors"][0]["released"] == 1
