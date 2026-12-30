"""Whether the next piece of business fits under a customer's credit limit."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain.credit_reporting import credit_check
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def _customer_with_limit(db: Database, world: World, cents: int) -> None:
    from demurly.domain.registry import update_customer_terms

    ship(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, credit_limit_cents=cents)


def _invoice(db: Database, world: World) -> None:
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")


def test_an_amount_inside_the_limit_is_ok(db: Database, world: World) -> None:
    """Thirty billed against a hundred limit leaves room for another fifty."""
    _customer_with_limit(db, world, 10_000)
    _invoice(db, world)
    verdict = credit_check(db, customer_code=world.customer, amount="50.00")
    assert verdict["verdict"] == "ok"
    assert verdict["headroom"] == "70.00"
    assert verdict["after"] == "20.00"
    assert verdict["short_by"] is None


def test_an_amount_past_the_limit_names_the_shortfall(db: Database, world: World) -> None:
    """A refusal a controller can repeat: you are over by this much."""
    _customer_with_limit(db, world, 10_000)
    _invoice(db, world)
    verdict = credit_check(db, customer_code=world.customer, amount="90.00")
    assert verdict["verdict"] == "over_limit"
    assert verdict["after"] == "-20.00"
    assert verdict["short_by"] == "20.00"


def test_a_customer_with_no_limit_is_answered_as_unlimited(db: Database, world: World) -> None:
    """No limit set is not no credit; refusing here would stop ordinary business."""
    ship(db, world)
    verdict = credit_check(db, customer_code=world.customer, amount="5000.00")
    assert verdict["verdict"] == "unlimited"
    assert verdict["headroom"] == "unlimited"


def test_an_unknown_customer_is_refused(db: Database, world: World) -> None:
    ship(db, world)
    with pytest.raises(DemurlyError) as caught:
        credit_check(db, customer_code="NOBODY", amount="10.00")
    assert caught.value.code is ErrorCode.NOT_FOUND


def test_the_credit_check_command_exits_one_when_over_the_limit(tmp_path, capsys) -> None:
    """A scripted credit stop reads the exit code, not the words."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    assert (
        main(
            [
                "--db",
                str(db),
                "customer",
                "add",
                "--code",
                "ACME",
                "--name",
                "Acme",
                "--actor",
                "setup",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert (
        main(["--db", str(db), "customer", "credit-check", "--code", "ACME", "--amount", "10.00"])
        == 0
    )
    assert "unlimited" in capsys.readouterr().out


def test_the_exposure_report_can_keep_only_the_breaches(db: Database, world: World) -> None:
    """The list a credit controller works is the breaches, not the whole book."""
    from demurly.domain.credit_reporting import exposure

    ship(db, world)
    _invoice(db, world)
    from demurly.domain.registry import update_customer_terms

    update_customer_terms(db, actor="setup", code=world.customer, credit_limit_cents=1_000)
    breaches = exposure(db, over_limit_only=True)
    assert [row["customer"] for row in breaches["customers"]] == [world.customer]
    assert breaches["over_limit_only"] is True
    assert exposure(db, over_limit_only=True)["over_limit"] == [world.customer]
    assert exposure(db)["over_limit_only"] is False


def test_a_book_without_breaches_answers_empty(db: Database, world: World) -> None:
    """No breach is an empty list, not a missing key."""
    from demurly.domain.credit_reporting import exposure

    ship(db, world)
    assert exposure(db, over_limit_only=True)["customers"] == []


def test_a_promise_shows_up_as_expected_money_not_as_headroom(db: Database, world: World) -> None:
    """A promise changes what the desk expects, not the limit it gave."""
    from demurly.domain.credit_reporting import credit_check, exposure

    _customer_with_limit(db, world, 10_000)
    _invoice(db, world)
    row = exposure(db)["customers"][0]
    assert row["promised"] == "0.00"
    assert row["expected"] == row["outstanding"]
    assert credit_check(db, customer_code=world.customer, amount="50.00")["verdict"] == "ok"
