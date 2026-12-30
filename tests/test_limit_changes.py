"""Credit limits, and every time somebody moved one."""

from __future__ import annotations

import pytest

from conftest import World
from demurly.cli.main import main
from demurly.domain.limit_changes import change_limit, limit_history
from demurly.domain.registry import register_customer
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def test_a_limit_moves_and_the_reason_is_kept(db: Database, world: World) -> None:
    """A limit is the number that decides how much money is at risk."""
    change = change_limit(
        db, actor="credit-control", customer_code=world.customer, amount="5000", reason="good year"
    )
    assert change["to"] == "5000.00"
    assert change["direction"] == "raised"
    history = limit_history(db)
    assert history["count"] == 1
    assert history["changes"][0]["reason"] == "good year"
    assert history["changes"][0]["actor"] == "credit-control"


def test_a_limit_cannot_move_without_a_reason(db: Database, world: World) -> None:
    """A drop stops a customer's bookings; the reason is what the desk shows."""
    with pytest.raises(DemurlyError) as refusal:
        change_limit(
            db, actor="credit-control", customer_code=world.customer, amount="100", reason="  "
        )
    assert refusal.value.code == ErrorCode.INVALID_VALUE


def test_moving_a_limit_to_where_it_already_is_is_refused(db: Database, world: World) -> None:
    change_limit(db, actor="credit-control", customer_code=world.customer, amount="100", reason="a")
    with pytest.raises(DemurlyError) as refusal:
        change_limit(
            db, actor="credit-control", customer_code=world.customer, amount="100", reason="b"
        )
    assert refusal.value.code == ErrorCode.INVALID_VALUE


def test_a_lowered_limit_says_so(db: Database, world: World) -> None:
    change_limit(
        db, actor="credit-control", customer_code=world.customer, amount="900", reason="first"
    )
    change_limit(
        db, actor="credit-control", customer_code=world.customer, amount="200", reason="late twice"
    )
    history = limit_history(db, customer_code=world.customer)
    assert history["lowered"] == 1
    assert history["changes"][0]["direction"] == "lowered"
    assert history["changes"][0]["reason"] == "late twice"


def test_the_history_answers_for_one_account(db: Database, world: World) -> None:
    register_customer(db, actor="setup", code="BETA", name="Beta Trading")
    change_limit(db, actor="credit-control", customer_code=world.customer, amount="700", reason="a")
    change_limit(db, actor="credit-control", customer_code="BETA", amount="300", reason="b")
    history = limit_history(db, customer_code="BETA")
    assert history["count"] == 1
    assert history["changes"][0]["customer"] == "BETA"


def test_the_change_and_the_history_reach_the_parser(db: Database, world: World, capsys) -> None:
    assert (
        main(
            [
                "--db",
                str(db.path),
                "customer",
                "limit",
                "--code",
                world.customer,
                "--amount",
                "4000",
                "--reason",
                "good year",
                "--actor",
                "credit-control",
            ]
        )
        == 0
    )
    assert "good year" in capsys.readouterr().out
    assert main(["--db", str(db.path), "report", "limit-history"]) == 0
    assert "credit-control" in capsys.readouterr().out


def test_the_changes_are_read_month_by_month(db: Database, world: World) -> None:
    """A quarter of tightening is a policy shift; one decision is not."""
    change_limit(
        db, actor="credit-control", customer_code=world.customer, amount="5000", reason="good year"
    )
    history = limit_history(db)
    month = history["by_month"][0]
    assert month["changes"] == 1
    assert month["raised"] == 1
    assert month["net_cents"] == int(history["changes"][0]["to_cents"]) - int(
        history["changes"][0]["from_cents"]
    )
    assert main(["--db", str(db.path), "report", "limit-history", "--by-month"]) == 0
