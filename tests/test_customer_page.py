"""The one page a controller opens when an account calls."""

from __future__ import annotations

import json

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.customer_page import customer_page
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _invoice(db: Database, world: World, *, issued_on: str = "2026-01-24") -> str:
    """Ship, price the period and issue the bill: what puts a number on the account."""
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    created = create_invoice(db, actor="desk", customer_code=world.customer, issued_on=issued_on)
    return str(created.invoice["number"])


def test_the_page_carries_what_is_owed(db: Database, world: World) -> None:
    _invoice(db, world)
    page = customer_page(db, customer_code=world.customer, as_of="2026-02-10")
    assert page["customer"] == world.customer
    assert page["outstanding"] != "0.00"
    assert page["action"]


def test_the_page_carries_what_was_agreed(db: Database, world: World) -> None:
    """A plan and a promise both belong on the page, not in two other reports."""
    invoice = _invoice(db, world)
    main(
        [
            "--db",
            str(db.path),
            "plan",
            "open",
            "--invoice",
            invoice,
            "--parts",
            "3",
            "--first-due",
            "2026-02-20",
            "--actor",
            "desk",
        ]
    )
    page = customer_page(db, customer_code=world.customer, as_of="2026-02-10")
    assert page["plans_count"] == 1
    assert page["on_plan"] != "0.00"
    assert page["plans"][0]["invoice"]


def test_the_page_says_when_the_account_is_held(db: Database, world: World) -> None:
    _invoice(db, world)
    main(
        [
            "--db",
            str(db.path),
            "credit",
            "hold",
            "--customer",
            world.customer,
            "--reason",
            "over limit",
            "--actor",
            "desk",
        ]
    )
    page = customer_page(db, customer_code=world.customer, as_of="2026-02-10")
    assert page["held_account"] is True
    assert page["hold_reason"] == "over limit"


def test_the_page_reaches_the_parser(db: Database, world: World, capsys) -> None:
    ship(db, world)
    assert main(["--db", str(db.path), "customer", "page", "--code", world.customer]) == 0
    assert "outstanding" in capsys.readouterr().out


def test_the_page_prints_as_json(db: Database, world: World, capsys) -> None:
    ship(db, world)
    assert main(["--db", str(db.path), "--json", "customer", "page", "--code", world.customer]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["customer"] == world.customer


def test_the_page_carries_money_the_desk_holds_for_the_customer(db: Database, world: World) -> None:
    """Money on account is the customer's, so the page names it even when it is nothing."""
    _invoice(db, world)
    page = customer_page(db, customer_code=world.customer, as_of="2026-02-10")
    assert page["credit"] == "0.00"
    assert page["credit_cents"] == 0


def test_the_page_carries_the_value_of_the_drawer(db: Database, world: World) -> None:
    from demurly.domain.cheques import register_cheque

    _invoice(db, world)
    register_cheque(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-20",
        due_on="2026-02-20",
        amount="15.00",
        reference="CHQ-PG1",
    )
    page = customer_page(db, customer_code=world.customer, as_of="2026-02-10")
    assert page["cheques_value"] == "15.00"


def test_the_page_says_how_risky_the_account_is(db: Database, world: World) -> None:
    """The call is usually about whether to extend, so the score belongs on the page."""
    _invoice(db, world)
    page = customer_page(db, customer_code=world.customer, as_of="2026-06-10")
    assert page["risk_score"] > 0
    assert page["risk_reason"] != "not scored"
