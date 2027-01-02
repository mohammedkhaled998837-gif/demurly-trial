"""How long the boxes stay, and how often the desk earns nothing for the wait."""

from __future__ import annotations

from dataclasses import replace

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.container_turn import container_turn
from demurly.domain.period_admin import compute_period
from demurly.domain.registry import register_container
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def test_a_finished_cycle_carries_its_turn_days(db: Database, world: World) -> None:
    """Discharge to empty return is the wait the desk is paid for."""
    ship(db, world)
    payload = container_turn(db)
    cycle = payload["cycles"][0]
    assert cycle["days"] == 15
    assert payload["average_days"] == 15.0
    assert cycle["free_days"] is None


def test_a_box_still_out_has_no_turn_yet(db: Database, world: World) -> None:
    """A cycle still running is not a fast one, so it stays out of the average."""
    ship(db, world, empty_return=None)
    payload = container_turn(db)
    assert payload["open"] == 1
    assert payload["average_days"] == 0.0
    assert payload["by_customer"][0]["open"] == 1


def _second_box(db: Database, world: World, *, back: bool) -> None:
    """Another box on the same booking, discharged on the same day."""
    other = replace(world, container="MSKU1234565")
    register_container(
        db,
        actor="setup",
        number=other.container,
        type_code=world.type_code,
        carrier_code=world.carrier,
    )
    ship(db, other, empty_return="2026-01-25" if back else None)


def test_one_box_still_out_keeps_the_booking_open(db: Database, world: World) -> None:
    ship(db, world)
    _second_box(db, world, back=False)
    payload = container_turn(db)
    assert (payload["open"], payload["waiting"]) == (1, 0)
    assert payload["cycles"][0]["days"] is None
    assert payload["average_days"] == 0.0


def test_the_last_box_back_closes_the_booking(db: Database, world: World) -> None:
    ship(db, world)
    _second_box(db, world, back=True)
    payload = container_turn(db)
    assert payload["open"] == 0
    assert payload["cycles"][0]["days"] == 20


def test_a_booking_whose_box_has_not_arrived_is_waiting_not_open(
    db: Database, world: World
) -> None:
    payload = container_turn(db)
    assert payload["count"] == 1
    assert (payload["open"], payload["waiting"]) == (0, 1)
    assert payload["by_customer"][0]["open"] == 0
    assert payload["by_customer"][0]["average_days"] == 0.0


def test_a_charged_cycle_shows_the_desk_was_paid(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    payload = container_turn(db)
    cycle = payload["cycles"][0]
    assert cycle["charged"] is True
    assert cycle["free_days"] == 5
    assert cycle["days_over_free"] == 10
    assert payload["charged_share"] == 100.0
    assert payload["by_customer"][0]["charged_share"] == 100.0


def test_the_carrier_rollup_is_answered_too(db: Database, world: World) -> None:
    ship(db, world)
    payload = container_turn(db)
    assert payload["by_carrier"][0]["carrier"] == world.carrier
    assert payload["by_carrier"][0]["average_days"] == 15.0


def test_the_turn_can_be_read_month_by_month(db: Database, world: World) -> None:
    """A turn that drifts out by a day a month is the tariff going stale."""
    ship(db, world)
    payload = container_turn(db)
    month = payload["by_month"][0]
    assert month["month"] == "2026-01"
    assert month["average_days"] == 15.0


def test_the_turn_is_read_per_trade(db: Database, world: World) -> None:
    """A trade whose boxes sit longer is a trade the free time is wrong for."""
    ship(db, world)
    payload = container_turn(db)
    segment = payload["by_segment"][0]
    assert segment["segment"] == "unassigned"
    assert segment["cycles"] == 1
    assert segment["average_days"] == 15.0
    assert main(["--db", str(db.path), "report", "container-turn", "--by-segment"]) == 0
