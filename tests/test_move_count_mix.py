"""A box with seven moves went back and forth."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.move_count_mix import move_count_mix
from demurly.store.db import Database


def test_an_ordinary_cycle_is_two_or_three_moves(db: Database, world: World) -> None:
    ship(db, world)
    payload = move_count_mix(db)
    assert payload["containers"] == 1
    assert payload["moves"] == 3
    assert payload["average_moves"] == 3.0
    counts = {row["band"]: row["containers"] for row in payload["bands"]}
    assert counts["two or three"] == 1
    assert counts["one move"] == 0
    assert payload["quiet_containers"] == 0


def test_a_box_with_nothing_recorded_is_counted_apart(db: Database, world: World) -> None:
    """The fixture registers a box and records no moves against it."""
    payload = move_count_mix(db)
    assert payload["containers"] == 1
    assert payload["moves"] == 0
    assert payload["average_moves"] == 0.0
    assert payload["quiet_containers"] == 1
    assert all(row["containers"] == 0 for row in payload["bands"])


def test_the_bands_cover_every_box(db: Database, world: World) -> None:
    ship(db, world)
    payload = move_count_mix(db)
    assert sum(int(row["containers"]) for row in payload["bands"]) == payload["containers"]
    assert round(sum(row["share"] for row in payload["bands"]), 1) == 100.0
