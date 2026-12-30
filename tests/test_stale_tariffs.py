"""A price set a year ago was set against a year of costs since paid."""

from __future__ import annotations

from conftest import World
from demurly.domain.stale_tariffs import stale_tariffs
from demurly.store.db import Database


def test_a_fresh_tariff_is_left_alone(db: Database, world: World) -> None:
    assert stale_tariffs(db, as_of="2026-02-01", days=365)["count"] == 0


def test_a_price_older_than_the_window_is_listed(db: Database, world: World) -> None:
    """The list is what to read before a renewal, not a claim that the price is wrong."""
    db.connection.execute("UPDATE tariffs SET created_at = '2024-01-01T00:00:00+00:00'")
    db.connection.commit()
    payload = stale_tariffs(db, as_of="2026-02-01", days=365)
    assert payload["count"] == 2
    entry = payload["tariffs"][0]
    assert entry["carrier"] == world.carrier
    assert entry["age_days"] > 365
    assert payload["oldest_days"] == entry["age_days"]
    assert payload["by_carrier"][0]["tariffs"] == 2


def test_the_window_moves_the_line(db: Database, world: World) -> None:
    db.connection.execute("UPDATE tariffs SET created_at = '2025-12-01T00:00:00+00:00'")
    db.connection.commit()
    assert stale_tariffs(db, as_of="2026-02-01", days=365)["count"] == 0
    assert stale_tariffs(db, as_of="2026-02-01", days=30)["count"] == 2
