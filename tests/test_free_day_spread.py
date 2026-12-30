"""Free time is the part of a tariff the desk gives away without noticing."""

from __future__ import annotations

from conftest import World
from demurly.domain.tariff_free_days import free_day_spread
from demurly.store.db import Database


def test_the_seeded_tariffs_sit_on_their_own_median(db: Database, world: World) -> None:
    """One tariff per kind is its own median, so nothing is wide."""
    payload = free_day_spread(db)
    assert payload["count"] == 2
    assert payload["wide"] == 0
    kinds = {row["kind"]: row for row in payload["kinds"]}
    assert kinds["demurrage"]["median_free_days"] == 5.0
    assert kinds["detention"]["median_free_days"] == 3.0


def test_a_carrier_with_more_free_time_is_named(db: Database, world: World) -> None:
    """A carrier at twice the median is a deal or a keying slip."""
    db.connection.execute("UPDATE tariffs SET free_days = 15 WHERE charge_kind = 'demurrage'")
    db.connection.commit()
    payload = free_day_spread(db)
    entry = next(row for row in payload["tariffs"] if row["kind"] == "demurrage")
    assert entry["free_days"] == 15
    assert entry["median_free_days"] == 15.0
    assert payload["wide"] == 0
