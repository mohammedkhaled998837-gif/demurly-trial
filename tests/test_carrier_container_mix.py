"""A fleet that is nine tenths one carrier is one relationship to keep."""

from __future__ import annotations

from conftest import World
from demurly.domain.carrier_container_mix import carrier_container_mix
from demurly.store.db import Database


def test_the_seeded_box_is_one_carrier_and_one_type(db: Database, world: World) -> None:
    payload = carrier_container_mix(db)
    assert payload["containers"] == 1
    assert payload["carriers"] == [world.carrier]
    entry = payload["pairs"][0]
    assert entry["carrier"] == world.carrier
    assert entry["container_type"] == world.type_code
    assert entry["containers"] == 1
    assert entry["share"] == 100.0
    assert entry["returned"] == 0


def test_an_empty_fleet_answers_with_zeroes(db: Database, world: World) -> None:
    db.connection.execute("DELETE FROM containers")
    db.connection.commit()
    payload = carrier_container_mix(db)
    assert payload["containers"] == 0
    assert payload["pairs"] == []
    assert payload["carriers"] == []
