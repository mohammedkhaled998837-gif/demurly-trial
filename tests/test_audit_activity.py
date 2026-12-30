"""Read as a count the trail says who is carrying the desk."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.audit_activity import audit_activity
from demurly.domain.stops import record_stop
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def test_the_actor_that_did_the_most_leads(db: Database, world: World) -> None:
    ship(db, world)
    payload = audit_activity(db)
    assert payload["actions"] > 0
    assert len(payload["months"]) == 1
    names = [row["actor"] for row in payload["actors"]]
    assert "gatehouse" in names
    assert sum(row["actions"] for row in payload["actors"]) == payload["actions"]
    assert payload["rows"][0]["month"] == payload["months"][0]


def test_a_second_actor_gets_its_own_count(db: Database, world: World) -> None:
    ship(db, world)
    record_stop(
        db,
        actor="surveyor",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
        start_on="2026-01-06",
        end_on="2026-01-08",
        reason="terminal closure",
    )
    payload = audit_activity(db)
    names = [row["actor"] for row in payload["actors"]]
    assert "gatehouse" in names
    assert "surveyor" in names
    assert sum(row["actions"] for row in payload["actors"]) == payload["actions"]
