"""Free days are granted up to the day the box leaves, not past it."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.free_day_overrun import free_day_overrun
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _period(db: Database, world: World) -> int:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    return int(period["id"])


def test_a_period_inside_its_free_days_is_left_alone(db: Database, world: World) -> None:
    _period(db, world)
    assert free_day_overrun(db)["count"] == 0


def test_more_free_days_than_the_wait_is_named(db: Database, world: World) -> None:
    """A grant written against the wrong clock came out smaller than the desk meant."""
    period_id = _period(db, world)
    db.connection.execute(
        "UPDATE charge_periods SET free_days = elapsed_days + 4 WHERE id = ?", (period_id,)
    )
    db.connection.commit()
    payload = free_day_overrun(db)
    assert payload["count"] == 1
    entry = payload["periods"][0]
    assert entry["period"] == period_id
    assert entry["extra_days"] == 4
    assert payload["extra_days"] == 4
    assert payload["by_carrier"][0]["carrier"] == world.carrier
