"""A month of write-offs is a month of cleaning up."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.audit_action_mix import audit_action_mix
from demurly.store.db import Database


def test_the_busiest_action_leads_the_trail(db: Database, world: World) -> None:
    ship(db, world)
    payload = audit_action_mix(db)
    assert payload["rows"] > 0
    assert payload["count"] >= 1
    lead = payload["actions"][0]
    assert lead["rows"] == max(row["rows"] for row in payload["actions"])
    assert lead["last_at"]
    assert abs(sum(row["share"] for row in payload["actions"]) - 100.0) < 0.5


def test_the_move_actions_are_named_as_the_domain_writes_them(db: Database, world: World) -> None:
    ship(db, world)
    payload = audit_action_mix(db)
    names = [row["action"] for row in payload["actions"]]
    assert any("move" in name for name in names)
