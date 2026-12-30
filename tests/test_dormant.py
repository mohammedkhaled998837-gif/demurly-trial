"""Accounts that stopped sending work, and whether they still owe."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.dormant import dormant_accounts
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.registry import register_customer
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _bill(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")


def test_an_account_that_stopped_and_still_owes_is_named(db: Database, world: World) -> None:
    """It has lost the account and is still carrying its debt."""
    _bill(db, world)
    payload = dormant_accounts(db, as_of="2026-08-01")
    assert payload["count"] == 1
    account = payload["accounts"][0]
    assert account["owed_cents"] == 3000
    assert account["story"] == "lost the account and is still carrying its debt"


def test_an_account_that_stopped_with_a_clean_balance_is_a_different_story(
    db: Database, world: World
) -> None:
    register_customer(db, actor="setup", code="GONE", name="Gone Trading")
    payload = dormant_accounts(db, as_of="2026-08-01", customer_code="GONE")
    assert payload["count"] == 1
    account = payload["accounts"][0]
    assert account["story"] == "lost the account"
    assert account["never_billed"] is True


def test_a_recent_bill_keeps_the_account_off_the_list(db: Database, world: World) -> None:
    _bill(db, world)
    assert dormant_accounts(db, as_of="2026-02-01")["count"] == 0


def test_the_quiet_accounts_can_be_read_per_trade(db: Database, world: World) -> None:
    """A trade that stopped sending work is a conversation for whoever owns it."""
    from demurly.domain.registry import update_customer_terms

    _bill(db, world)
    update_customer_terms(db, actor="credit-control", code=world.customer, segment="traders")
    payload = dormant_accounts(db, as_of="2026-08-01")
    segment = payload["by_segment"][0]
    assert segment["segment"] == "TRADERS"
    assert segment["accounts"] == 1
    assert segment["owed_cents"] > 0


def test_the_segment_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    _bill(db, world)
    assert (
        main(["--db", str(db.path), "report", "dormant", "--as-of", "2026-08-01", "--by-segment"])
        == 0
    )
    assert "accounts" in capsys.readouterr().out


def test_the_quiet_accounts_are_read_by_their_last_bill(db: Database, world: World) -> None:
    """A month where several went quiet is a month the desk lost, not a slow drift."""
    _bill(db, world)
    payload = dormant_accounts(db, as_of="2026-08-01")
    month = payload["by_month"][0]
    assert month["month"] == "2026-01"
    assert month["accounts"] == 1
    assert main(["--db", str(db.path), "report", "dormant", "--by-month"]) == 0
