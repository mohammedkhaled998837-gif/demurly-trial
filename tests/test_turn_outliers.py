"""A cycle far above the usual turn is a phone call, not a statistic."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.turn_outliers import turn_outliers
from demurly.store.db import Database


def test_the_median_is_the_yardstick(db: Database, world: World) -> None:
    """One ordinary cycle is its own median, so it is not an outlier."""
    ship(db, world)
    payload = turn_outliers(db)
    assert payload["median_days"] == 15.0
    assert payload["count"] == 0


def test_a_cycle_above_the_line_is_named(db: Database, world: World) -> None:
    """A box that sat a month is worth a call once the line is set where it belongs."""
    ship(db, world, empty_return="2026-03-20")
    payload = turn_outliers(db, factor=0.5)
    assert payload["count"] == 1
    cycle = payload["cycles"][0]
    assert cycle["days"] == 74
    assert cycle["booking"] == world.booking
    assert cycle["times_median"] == 1.0


def test_the_factor_moves_the_line(db: Database, world: World) -> None:
    """A desk that only cares about four times the median gets an empty list."""
    ship(db, world, empty_return="2026-03-20")
    assert turn_outliers(db, factor=2.0)["count"] == 0
    assert turn_outliers(db, factor=1.5)["count"] == 0
    assert turn_outliers(db, factor=0.9)["count"] == 1
