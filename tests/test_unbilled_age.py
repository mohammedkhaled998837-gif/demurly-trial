"""A quarter-old bill is money that gets argued about when it finally goes out."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.period_admin import compute_period
from demurly.domain.unbilled_age import unbilled_age
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _closed(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )


def test_a_closed_clock_carries_the_wait(db: Database, world: World) -> None:
    _closed(db, world)
    payload = unbilled_age(db, as_of="2026-02-10")
    assert payload["count"] == 1
    entry = payload["periods"][0]
    assert entry["days_waiting"] == 29
    assert entry["band"] == "0-30"
    assert payload["amount"] == entry["amount"]


def test_an_old_wait_lands_in_the_last_band(db: Database, world: World) -> None:
    _closed(db, world)
    payload = unbilled_age(db, as_of="2026-06-30")
    bands = {row["band"]: row["periods"] for row in payload["bands"]}
    assert bands["90+"] == 1
    assert payload["oldest_days"] > 90


def test_the_amount_floor_drops_the_small_ones(db: Database, world: World) -> None:
    _closed(db, world)
    payload = unbilled_age(db, as_of="2026-02-10", min_amount_cents=10_000_000)
    assert payload["count"] == 0
    assert payload["bands"][0]["periods"] == 0


def test_the_wait_is_read_per_carrier(db: Database, world: World) -> None:
    """A carrier whose clocks close slowly is a carrier to argue with."""
    _closed(db, world)
    payload = unbilled_age(db, as_of="2026-02-10")
    assert payload["by_carrier"], "the carrier view should carry the waiting money"
    assert payload["by_carrier"][0]["periods"] == payload["count"]
    assert main(["--db", str(db.path), "report", "unbilled-age", "--by-carrier"]) == 0
