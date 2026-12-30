"""Every move is one gate transaction somebody keyed."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.move_kind_mix import move_kind_mix
from demurly.store.db import Database


def test_the_seeded_cycle_splits_across_the_kinds(db: Database, world: World) -> None:
    ship(db, world)
    payload = move_kind_mix(db)
    assert payload["moves"] == 3
    assert payload["count"] == 3
    assert abs(sum(row["share"] for row in payload["kinds"]) - 100.0) < 0.5
    assert all(row["containers"] == 1 for row in payload["kinds"])


def test_the_mix_reaches_the_parser(db: Database, world: World, capsys) -> None:
    ship(db, world)
    assert main(["--db", str(db.path), "report", "move-kind-mix"]) == 0
    assert "discharge" in capsys.readouterr().out
