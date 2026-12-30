"""Finished cycles nobody priced, and boxes nobody has moved in weeks."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.period_admin import compute_period
from demurly.domain.unpriced import unpriced
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def test_a_finished_cycle_with_no_charge_is_named(db: Database, world: World) -> None:
    """The work is done and no invoice will ever cover it."""
    ship(db, world)
    payload = unpriced(db, as_of="2026-02-10")
    assert payload["unpriced_count"] == 1
    row = payload["unpriced"][0]
    assert row["booking"] == world.booking
    assert "demurrage" in row["missing_kinds"]
    assert row["days_since"] > 0


def test_a_priced_cycle_is_clean(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    payload = unpriced(db, as_of="2026-02-10")
    assert all("demurrage" not in row["missing_kinds"] for row in payload["unpriced"])


def test_a_box_nobody_moved_is_stale(db: Database, world: World) -> None:
    """The clock is running, so nothing is lost yet, but nobody has looked."""
    ship(db, world, empty_return=None)
    payload = unpriced(db, as_of="2026-03-10", stale_days=30)
    assert payload["stale_count"] == 1
    assert payload["stale"][0]["days_quiet"] > 30
    assert payload["oldest_stale_days"] > 30


def test_a_box_that_moved_recently_is_not_stale(db: Database, world: World) -> None:
    ship(db, world, empty_return=None)
    assert unpriced(db, as_of="2026-01-20", stale_days=30)["stale_count"] == 0


def test_the_holes_can_be_read_per_carrier(db: Database, world: World) -> None:
    """A carrier whose cycles keep going unbilled is a process problem on that trade."""
    ship(db, world)
    payload = unpriced(db, as_of="2026-02-10")
    row = payload["by_carrier"][0]
    assert row["carrier"] == world.carrier
    assert row["unpriced"] == 1


def test_the_carrier_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    ship(db, world)
    assert main(["--db", str(db.path), "report", "unpriced", "--by-carrier"]) == 0
    assert world.carrier in capsys.readouterr().out


def test_the_holes_can_be_read_by_the_month_the_box_came_back(db: Database, world: World) -> None:
    """A month where cycles stopped being priced is a month billing broke."""
    ship(db, world)
    payload = unpriced(db, as_of="2026-02-10")
    month = payload["by_month"][0]
    assert month["month"] == "2026-01"
    assert month["unpriced"] == 1
