"""A trail that is all invoices is a desk billing."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.audit_entity_mix import audit_entity_mix
from demurly.domain.stops import record_stop
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def test_the_busiest_entity_leads(db: Database, world: World) -> None:
    ship(db, world)
    payload = audit_entity_mix(db)
    assert payload["rows"] > 0
    assert payload["count"] >= 1
    assert payload["entities"][0]["rows"] == max(row["rows"] for row in payload["entities"])
    assert abs(sum(row["share"] for row in payload["entities"]) - 100.0) < 0.5


def test_a_second_kind_of_record_gets_its_own_line(db: Database, world: World) -> None:
    ship(db, world)
    record_stop(
        db,
        actor="gatehouse",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
        start_on="2026-01-06",
        end_on="2026-01-07",
        reason="terminal closure",
    )
    payload = audit_entity_mix(db)
    names = [row["entity"] for row in payload["entities"]]
    assert len(names) >= 2
    assert all(row["last_at"] for row in payload["entities"])
