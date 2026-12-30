"""What each carrier costs the desk, in money and in argument."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.bookings import adjust_free_days
from demurly.domain.carrier_scorecard import carrier_scorecard
from demurly.domain.disputes import decide_dispute, open_dispute
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind, DisputeStatus
from demurly.store.db import Database


def _priced(db: Database, world: World) -> int:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    return int(period["id"])


def test_a_carrier_is_counted_with_what_it_billed(db: Database, world: World) -> None:
    _priced(db, world)
    payload = carrier_scorecard(db)
    carrier = payload["carriers"][0]
    assert carrier["carrier"] == world.carrier
    assert carrier["bookings"] == 1
    assert carrier["billable_days"] > 0
    assert carrier["billed_cents"] > 0
    assert payload["billed_cents"] == carrier["billed_cents"]


def test_what_a_dispute_gave_back_shows_against_the_carrier(db: Database, world: World) -> None:
    period_id = _priced(db, world)
    dispute = open_dispute(
        db,
        actor="desk",
        period_id=period_id,
        opened_on="2026-01-21",
        reason="carrier delay in releasing the delivery order",
    )
    decide_dispute(
        db,
        actor="supervisor",
        dispute_id=int(dispute["id"]),
        decision=DisputeStatus.UPHELD,
        decided_on="2026-01-23",
        waiver="10.00",
    )
    carrier = carrier_scorecard(db)["carriers"][0]
    assert carrier["disputes"] == 1
    assert carrier["upheld"] == 1
    assert carrier["waived"] == "10.00"
    assert carrier["waived_share"] > 0


def test_the_free_days_granted_are_counted_per_carrier(db: Database, world: World) -> None:
    _priced(db, world)
    adjust_free_days(
        db,
        actor="desk",
        code=world.booking,
        kind=ChargeKind.DEMURRAGE,
        days=2,
        reason="good customer",
    )
    carrier = carrier_scorecard(db)["carriers"][0]
    assert carrier["free_days_granted"] == 2


def test_a_carrier_with_nothing_billed_is_still_on_the_card(db: Database, world: World) -> None:
    """A carrier the desk never billed is a carrier to look at, not a blank row."""
    payload = carrier_scorecard(db)
    carrier = payload["carriers"][0]
    assert carrier["carrier"] == world.carrier
    assert carrier["billed_cents"] == 0
    assert carrier["average_days"] == 0.0


def test_the_scorecard_reaches_the_parser(db: Database, world: World, capsys) -> None:
    _priced(db, world)
    assert main(["--db", str(db.path), "report", "carrier-scorecard"]) == 0
    assert world.carrier in capsys.readouterr().out
