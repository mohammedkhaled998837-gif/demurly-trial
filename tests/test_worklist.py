"""The desk's day: everything due to be touched today, in one list."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.cheques import register_cheque
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.promises import promise_payment
from demurly.domain.worklist import worklist
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _invoice(db: Database, world: World) -> str:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    created = create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    return str(created.invoice["number"])


def test_a_promise_that_did_not_arrive_is_on_the_list(db: Database, world: World) -> None:
    """The first hour of the day goes on working out which report matters; this answers it."""
    number = _invoice(db, world)
    promise_payment(
        db, actor="credit-control", invoice_number=number, promised_on="2026-02-05", amount="10.00"
    )
    payload = worklist(db, as_of="2026-02-10")
    assert payload["count"] == 1
    assert payload["items"][0]["kind"] == "promise"
    assert payload["items"][0]["due_in_days"] == -5
    assert payload["late"] == 1


def test_a_promise_due_later_is_not_today_s_work(db: Database, world: World) -> None:
    number = _invoice(db, world)
    promise_payment(
        db, actor="credit-control", invoice_number=number, promised_on="2026-03-05", amount="10.00"
    )
    assert worklist(db, as_of="2026-02-10")["count"] == 0


def test_paper_falling_due_inside_the_window_is_on_the_list(db: Database, world: World) -> None:
    register_cheque(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-02",
        due_on="2026-02-14",
        amount="30.00",
        reference="CHQ-W1",
    )
    payload = worklist(db, as_of="2026-02-10")
    assert payload["items"][0]["kind"] == "cheque"
    assert payload["items"][0]["action"] == "cheque falls due this week"


def test_a_cheque_next_month_is_not_on_the_list(db: Database, world: World) -> None:
    register_cheque(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-02",
        due_on="2026-03-20",
        amount="30.00",
        reference="CHQ-W2",
    )
    assert worklist(db, as_of="2026-02-10")["count"] == 0


def test_the_list_groups_what_it_found(db: Database, world: World) -> None:
    number = _invoice(db, world)
    promise_payment(
        db, actor="credit-control", invoice_number=number, promised_on="2026-02-05", amount="10.00"
    )
    register_cheque(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-02",
        due_on="2026-02-12",
        amount="20.00",
        reference="CHQ-W3",
    )
    payload = worklist(db, as_of="2026-02-10")
    assert {row["kind"] for row in payload["by_kind"]} == {"promise", "cheque"}
    assert payload["amount_cents"] > 0


def test_the_list_reaches_the_parser(db: Database, world: World, capsys) -> None:
    number = _invoice(db, world)
    promise_payment(
        db, actor="credit-control", invoice_number=number, promised_on="2026-02-05", amount="10.00"
    )
    assert main(["--db", str(db.path), "report", "worklist", "--as-of", "2026-02-10"]) == 0
    out = capsys.readouterr().out
    assert "promise" in out
    assert world.customer in out


def test_the_day_is_read_per_trade(db: Database, world: World) -> None:
    """Where the day goes is a trade question before it is a customer question."""
    number = _invoice(db, world)
    promise_payment(
        db, actor="credit-control", invoice_number=number, promised_on="2026-02-05", amount="10.00"
    )
    payload = worklist(db, as_of="2026-02-10")
    assert payload["items"][0]["segment"] == "unassigned"
    assert payload["by_segment"][0]["items"] == 1
    assert payload["by_segment"][0]["late"] == 1
    assert main(["--db", str(db.path), "report", "worklist", "--by-segment"]) == 0
