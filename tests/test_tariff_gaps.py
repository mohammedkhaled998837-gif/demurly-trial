"""A clock nobody can price stops at the bill."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.tariff_gaps import tariff_gaps
from demurly.store.db import Database


def test_a_live_booking_on_a_priced_combination_has_no_gap(db: Database, world: World) -> None:
    """The fixture world ships on a booking whose carrier and box are priced."""
    ship(db, world, empty_return=None)
    assert tariff_gaps(db)["count"] == 0


def test_the_gap_names_the_carrier_and_the_boxes_behind_it(db: Database, world: World) -> None:
    """A combination with no tariff is work the desk cannot turn into money."""
    ship(db, world, empty_return=None)
    db.connection.execute("UPDATE tariffs SET active = 0")
    db.connection.commit()
    payload = tariff_gaps(db)
    assert payload["count"] >= 1
    entry = payload["gaps"][0]
    assert entry["carrier"]
    assert entry["kind"] in ("demurrage", "detention")
    assert entry["bookings"] >= 1
    assert world.booking in entry["booking_codes"]


def test_a_closed_booking_is_not_the_desk_s_problem(db: Database, world: World) -> None:
    """A booking that closed is billed or lost; a missing tariff there changes nothing."""
    ship(db, world)
    db.connection.execute("UPDATE tariffs SET active = 0")
    db.connection.execute("UPDATE bookings SET status = 'closed'")
    db.connection.commit()
    assert tariff_gaps(db)["count"] == 0
