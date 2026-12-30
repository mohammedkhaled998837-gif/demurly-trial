"""Taking a customer off the book, and refusing to hide a debt."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.registry import register_customer, retire_customer
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import organisation
from demurly.store.db import Database


def _owing(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")


def test_a_clean_account_comes_off_the_book(db: Database, world: World) -> None:
    retired = retire_customer(db, actor="credit-control", code=world.customer, reason="closed")
    assert retired["active"] is False
    assert organisation.get_customer(db.connection, world.customer)["active"] == 0


def test_an_account_that_owes_money_is_refused(db: Database, world: World) -> None:
    """Retiring it would take the debt out of the ageing while it is still owed."""
    _owing(db, world)
    with pytest.raises(DemurlyError) as refusal:
        retire_customer(db, actor="credit-control", code=world.customer, reason="closed")
    assert refusal.value.code == ErrorCode.TRANSITION_BLOCKED
    assert "owes" in str(refusal.value)
    assert organisation.get_customer(db.connection, world.customer)["active"] == 1


def test_a_retirement_needs_a_reason(db: Database, world: World) -> None:
    with pytest.raises(DemurlyError) as refusal:
        retire_customer(db, actor="credit-control", code=world.customer, reason="  ")
    assert refusal.value.code == ErrorCode.INVALID_VALUE


def test_retiring_twice_is_refused(db: Database, world: World) -> None:
    retire_customer(db, actor="credit-control", code=world.customer, reason="closed")
    with pytest.raises(DemurlyError) as refusal:
        retire_customer(db, actor="credit-control", code=world.customer, reason="closed")
    assert refusal.value.code == ErrorCode.TRANSITION_BLOCKED


def test_the_retirement_reaches_the_parser(db: Database, world: World, capsys) -> None:
    register_customer(db, actor="setup", code="GONE", name="Gone Trading")
    assert (
        main(
            [
                "--db",
                str(db.path),
                "customer",
                "retire",
                "--code",
                "GONE",
                "--reason",
                "closed",
                "--actor",
                "credit-control",
            ]
        )
        == 0
    )
    assert "GONE" in capsys.readouterr().out
