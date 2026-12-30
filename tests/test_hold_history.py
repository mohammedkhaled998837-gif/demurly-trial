"""Every stop the desk placed on an account, and how it came off."""

from __future__ import annotations

from conftest import World
from demurly.cli.main import main
from demurly.domain.credit_holds import place_credit_hold, release_credit_hold
from demurly.domain.hold_history import hold_history
from demurly.store.db import Database


def test_a_standing_stop_is_counted_with_its_days(db: Database, world: World) -> None:
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-02-01",
    )
    payload = hold_history(db, as_of="2026-02-21")
    assert payload["count"] == 1
    assert payload["standing"] == 1
    assert payload["holds"][0]["days"] == 20
    assert payload["longest_open_days"] == 20


def test_a_stop_that_came_off_says_when_and_by_whom(db: Database, world: World) -> None:
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-02-01",
    )
    release_credit_hold(
        db,
        actor="manager",
        customer_code=world.customer,
        reason="paid in full",
        released_on="2026-02-20",
    )
    payload = hold_history(db, as_of="2026-03-01")
    hold = payload["holds"][0]
    assert hold["open"] is False
    assert hold["days"] == 19
    assert hold["released_by"] == "manager"
    assert payload["average_days"] == 19.0


def test_a_stop_lifted_within_a_week_bought_nothing(db: Database, world: World) -> None:
    """A stop that comes off in three days was a threat, not a decision."""
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-02-01",
    )
    release_credit_hold(
        db,
        actor="manager",
        customer_code=world.customer,
        reason="complaint",
        released_on="2026-02-04",
    )
    payload = hold_history(db, as_of="2026-03-01")
    assert payload["short_stops"] == 1


def test_the_report_answers_for_one_account(db: Database, world: World) -> None:
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-02-01",
    )
    payload = hold_history(db, as_of="2026-02-21", customer_code=world.customer)
    assert payload["count"] == 1


def test_the_stops_can_be_read_by_why_they_went_on(db: Database, world: World) -> None:
    """The same reason ten times is a policy problem, not ten customers."""
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-02-01",
    )
    payload = hold_history(db, as_of="2026-02-21")
    reason = payload["by_reason"][0]
    assert reason["reason"] == "over limit"
    assert reason["holds"] == 1
    assert reason["open"] == 1


def test_the_reason_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-02-01",
    )
    assert main(["--db", str(db.path), "report", "hold-history", "--by-reason"]) == 0
    assert "over limit" in capsys.readouterr().out


def test_the_stops_are_read_per_trade(db: Database, world: World, capsys) -> None:
    """A trade that keeps getting stopped is a trade priced wrong, not a bad payer."""
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-02-01",
    )
    payload = hold_history(db, as_of="2026-02-21")
    assert payload["by_segment"][0]["holds"] == 1
    assert payload["by_segment"][0]["open"] == 1
    assert main(["--db", str(db.path), "report", "hold-history", "--by-segment"]) == 0


def test_the_stops_are_read_by_the_month_placed(db: Database, world: World) -> None:
    """A month of heavy stopping is a policy problem, not a single bad week."""
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-02-01",
    )
    payload = hold_history(db, as_of="2026-02-21")
    assert payload["by_month"][0]["month"] == "2026-02"
    assert payload["by_month"][0]["holds"] == 1
    assert main(["--db", str(db.path), "report", "hold-history", "--by-month"]) == 0


def test_the_stops_are_read_by_who_lifted_them(db: Database, world: World) -> None:
    """A stop lifted in a day by one person and held a month by another shows here."""
    place_credit_hold(
        db,
        actor="credit-control",
        customer_code=world.customer,
        reason="over limit",
        placed_on="2026-02-01",
    )
    release_credit_hold(
        db,
        actor="supervisor",
        customer_code=world.customer,
        released_on="2026-02-03",
        reason="paid",
    )
    payload = hold_history(db, as_of="2026-02-21")
    entry = payload["by_releaser"][0]
    assert entry["released_by"] == "supervisor"
    assert entry["holds"] == 1
    assert entry["within_week"] == 1
    assert main(["--db", str(db.path), "report", "hold-history", "--by-releaser"]) == 0
