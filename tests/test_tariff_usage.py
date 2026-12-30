"""A tariff nobody prices against is a row maintained for nothing."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.period_admin import compute_period
from demurly.domain.tariff_usage import tariff_usage
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def test_a_priced_period_names_its_tariff(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    payload = tariff_usage(db)
    assert payload["count"] == 1
    assert payload["periods"] == 1
    entry = payload["tariffs"][0]
    assert world.carrier in entry["tariff"]
    assert world.type_code in entry["tariff"]
    assert "demurrage" in entry["tariff"]
    assert entry["share"] == 100.0
    assert int(entry["amount_cents"]) > 0


def test_two_kinds_are_two_lines(db: Database, world: World) -> None:
    ship(db, world)
    for kind in (ChargeKind.DEMURRAGE, ChargeKind.DETENTION):
        compute_period(
            db,
            actor="desk",
            container_number=world.container,
            booking_code=world.booking,
            kind=kind,
        )
    payload = tariff_usage(db)
    assert payload["count"] == 2
    assert payload["periods"] == 2
    assert round(sum(row["share"] for row in payload["tariffs"]), 1) == 100.0
