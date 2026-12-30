"""How the desk's disputes end, and how long they take to end."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.dispute_outcomes import dispute_outcomes
from demurly.domain.disputes import decide_dispute, open_dispute
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind, DisputeStatus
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


def _disputed(db: Database, world: World, *, opened_on: str = "2026-01-21") -> int:
    dispute = open_dispute(
        db,
        actor="desk",
        period_id=_period(db, world),
        opened_on=opened_on,
        reason="carrier delay in releasing the delivery order",
    )
    return int(dispute["id"])


def test_a_won_dispute_is_counted_with_what_it_kept(db: Database, world: World) -> None:
    dispute_id = _disputed(db, world)
    decide_dispute(
        db,
        actor="supervisor",
        dispute_id=dispute_id,
        decision=DisputeStatus.REJECTED,
        decided_on="2026-01-25",
    )
    payload = dispute_outcomes(db)
    assert payload["count"] == 1
    assert payload["by_outcome"][0]["outcome"] == "rejected"
    assert payload["by_outcome"][0]["waived_cents"] == 0
    assert payload["by_customer"][0]["rejected"] == 1


def test_a_lost_dispute_says_what_was_given_away(db: Database, world: World) -> None:
    dispute_id = _disputed(db, world)
    decide_dispute(
        db,
        actor="supervisor",
        dispute_id=dispute_id,
        decision=DisputeStatus.UPHELD,
        decided_on="2026-01-25",
        waiver="10.00",
    )
    payload = dispute_outcomes(db)
    assert payload["waived"] == "10.00"
    assert payload["by_outcome"][0]["outcome"] == "upheld"
    assert payload["by_customer"][0]["upheld"] == 1


def test_the_days_taken_are_measured_and_an_open_one_is_not_counted(
    db: Database, world: World
) -> None:
    """An open dispute has no answer yet, so counting it as slow is a lie."""
    dispute_id = _disputed(db, world, opened_on="2026-01-21")
    decide_dispute(
        db,
        actor="supervisor",
        dispute_id=dispute_id,
        decision=DisputeStatus.WITHDRAWN,
        decided_on="2026-01-31",
    )
    payload = dispute_outcomes(db)
    assert payload["average_days"] == 10.0
    assert payload["open"] == 0


def test_the_decisions_can_be_read_per_person(db: Database, world: World) -> None:
    """Who decides, and how often they give way, is a control question."""
    dispute_id = _disputed(db, world)
    decide_dispute(
        db,
        actor="supervisor",
        dispute_id=dispute_id,
        decision=DisputeStatus.UPHELD,
        decided_on="2026-01-25",
        waiver="10.00",
    )
    payload = dispute_outcomes(db)
    actor = payload["by_actor"][0]
    assert actor["decided_by"] == "supervisor"
    assert actor["upheld_share"] == 100.0
    assert actor["waived"] == "10.00"


def test_the_actor_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    dispute_id = _disputed(db, world)
    decide_dispute(
        db,
        actor="supervisor",
        dispute_id=dispute_id,
        decision=DisputeStatus.REJECTED,
        decided_on="2026-01-25",
    )
    assert main(["--db", str(db.path), "report", "dispute-outcomes", "--by-actor"]) == 0
    assert "supervisor" in capsys.readouterr().out


def test_the_disputes_can_be_read_per_carrier(db: Database, world: World) -> None:
    """Which carrier's charges keep being contested is a fact about that carrier."""
    dispute_id = _disputed(db, world)
    decide_dispute(
        db,
        actor="supervisor",
        dispute_id=dispute_id,
        decision=DisputeStatus.UPHELD,
        decided_on="2026-01-25",
        waiver="10.00",
    )
    payload = dispute_outcomes(db)
    carrier = payload["by_carrier"][0]
    assert carrier["carrier"] == world.carrier
    assert carrier["upheld"] == 1
    assert carrier["waived"] == "10.00"


def test_the_disputes_are_read_by_the_month_opened(db: Database, world: World) -> None:
    """A month of lost arguments should show against the months that held."""
    dispute_id = _disputed(db, world)
    decide_dispute(
        db,
        actor="supervisor",
        dispute_id=dispute_id,
        decision=DisputeStatus.REJECTED,
        decided_on="2026-01-25",
    )
    payload = dispute_outcomes(db)
    month = payload["by_month"][0]
    assert month["month"] == "2026-01"
    assert month["disputes"] == 1
    assert main(["--db", str(db.path), "report", "dispute-outcomes", "--by-month"]) == 0
