"""Six rows and one live is a rate re-keyed five times."""

from __future__ import annotations

from conftest import World
from demurly.domain.tariff_version_mix import tariff_version_mix
from demurly.store.db import Database


def test_the_seeded_tariffs_are_live(db: Database, world: World) -> None:
    payload = tariff_version_mix(db)
    assert payload["count"] >= 1
    assert payload["versions"] >= 1
    assert payload["live"] == payload["versions"]
    assert payload["doubled"] == 0
    entry = payload["pairs"][0]
    assert world.carrier in entry["tariff"]
    assert entry["retired"] == 0
    assert entry["latest_at"]


def test_a_retired_row_shows_beside_the_live_one(db: Database, world: World) -> None:
    db.connection.execute("UPDATE tariffs SET active = 0 WHERE id = (SELECT min(id) FROM tariffs)")
    db.connection.commit()
    payload = tariff_version_mix(db)
    assert payload["live"] == payload["versions"] - 1
    assert payload["pairs"][0]["retired"] == 1
