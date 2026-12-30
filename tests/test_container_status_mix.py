"""A third of the boxes still out is demurrage the desk is paying."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.container_status_mix import container_status_mix
from demurly.store.db import Database


def test_the_seeded_box_carries_its_state(db: Database, world: World) -> None:
    payload = container_status_mix(db)
    assert payload["containers"] == 1
    assert payload["count"] == 1
    assert payload["states"][0]["share"] == 100.0


def test_a_returned_box_moves_to_its_own_state(db: Database, world: World) -> None:
    ship(db, world)
    payload = container_status_mix(db)
    statuses = {row["status"] for row in payload["states"]}
    assert "returned" in statuses
    assert sum(int(row["containers"]) for row in payload["states"]) == payload["containers"]


def test_the_mix_reaches_the_parser(db: Database, world: World, capsys) -> None:
    ship(db, world)
    assert main(["--db", str(db.path), "report", "container-status-mix"]) == 0
    assert "returned" in capsys.readouterr().out
