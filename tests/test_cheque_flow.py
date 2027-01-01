"""The drawer month by month: paper in, money out, paper back."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.cheque_flow import cheque_flow
from demurly.domain.cheques import (
    bounce_cheque,
    clear_cheque,
    register_cheque,
)
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _invoice(db: Database, world: World) -> str:
    """Bill the cycle: clearing a cheque pays an invoice, so the invoice has to exist."""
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


def _cheque(db: Database, world: World, **overrides: object) -> dict:
    fields: dict = {
        "actor": "cashier",
        "customer_code": world.customer,
        "received_on": "2026-02-01",
        "due_on": "2026-03-01",
        "amount": "40.00",
        "reference": "CHQ-F1",
        "bank": "NBE",
    }
    fields.update(overrides)
    return register_cheque(db, **fields)


def test_a_month_counts_the_paper_it_took(db: Database, world: World) -> None:
    _cheque(db, world, reference="CHQ-F1")
    _cheque(db, world, reference="CHQ-F2", amount="60.00")
    payload = cheque_flow(db)
    month = payload["months"][0]
    assert month["month"] == "2026-02"
    assert month["cheques"] == 2
    assert month["received"] == "100.00"
    assert payload["received"] == "100.00"


def test_the_month_says_how_much_came_back(db: Database, world: World) -> None:
    """A third of a month's paper bouncing is a credit decision, not a mistake."""
    _cheque(db, world, reference="CHQ-F1", amount="30.00")
    second = _cheque(db, world, reference="CHQ-F2", amount="70.00")
    bounce_cheque(
        db, actor="cashier", cheque_id=int(second["id"]), bounced_on="2026-03-02", reason="returned"
    )
    payload = cheque_flow(db)
    month = payload["months"][0]
    assert month["bounced"] == 0
    assert month["bounced_amount"] == "0.00"
    assert month["bounce_rate"] == 0.0
    assert month["held_amount"] == "100.00"
    returned = payload["months"][1]
    assert returned["month"] == "2026-03"
    assert returned["bounced"] == 1
    assert returned["bounced_amount"] == "70.00"
    assert returned["held_amount"] == "30.00"
    assert cheque_flow(db, since="2026-03-01")["held"] == "30.00"
    assert payload["bounce_rate"] == 70.0


def test_the_clearing_days_ignore_the_paper_still_waiting(db: Database, world: World) -> None:
    """One cheque still in the drawer must not make the month look slow."""
    _invoice(db, world)
    _cheque(db, world, reference="CHQ-F1", received_on="2026-02-01")
    first = _cheque(db, world, reference="CHQ-F2", amount="10.00")
    clear_cheque(db, actor="cashier", cheque_id=int(first["id"]), cleared_on="2026-02-11")
    month = cheque_flow(db)["months"][0]
    assert month["cleared"] == 1
    assert month["clearing_days"] == 10.0
    assert month["held"] == 1
    assert month["cheques"] == 2


def test_the_months_come_back_in_order(db: Database, world: World) -> None:
    _cheque(db, world, reference="CHQ-F1", received_on="2026-01-05", due_on="2026-02-05")
    _cheque(db, world, reference="CHQ-F2", received_on="2026-03-05", due_on="2026-04-05")
    payload = cheque_flow(db)
    assert [month["month"] for month in payload["months"]] == ["2026-01", "2026-03"]


def test_the_window_starts_at_a_month(db: Database, world: World) -> None:
    _cheque(db, world, reference="CHQ-F1", received_on="2026-01-05", due_on="2026-02-05")
    _cheque(db, world, reference="CHQ-F2", received_on="2026-03-05", due_on="2026-04-05")
    payload = cheque_flow(db, since="2026-02-01")
    assert [month["month"] for month in payload["months"]] == ["2026-03"]


def test_the_paper_groups_by_the_bank_on_it(db: Database, world: World) -> None:
    """A bank whose paper keeps coming back is a risk the drawer should name."""
    _cheque(db, world, reference="CHQ-B1", bank="NBE", amount="30.00")
    _cheque(db, world, reference="CHQ-B2", bank="NBE", amount="70.00")
    other = _cheque(db, world, reference="CHQ-B3", bank="CIB", amount="20.00")
    bounce_cheque(
        db, actor="cashier", cheque_id=int(other["id"]), bounced_on="2026-03-02", reason="returned"
    )
    payload = cheque_flow(db)
    banks = {row["bank"]: row for row in payload["by_bank"]}
    assert banks["CIB"]["bounce_rate"] == 100.0
    assert banks["NBE"]["bounce_rate"] == 0.0
    assert banks["NBE"]["received"] == "100.00"


def test_a_cheque_without_a_bank_says_so(db: Database, world: World) -> None:
    """A row called nothing is worse than a row that says the bank was not recorded."""
    _cheque(db, world, reference="CHQ-B4", bank="")
    payload = cheque_flow(db)
    assert payload["by_bank"][0]["bank"] == "bank not recorded"


def test_the_bank_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    _cheque(db, world, reference="CHQ-B5", bank="NBE")
    assert main(["--db", str(db.path), "report", "cheque-flow", "--by-bank"]) == 0
    assert "NBE" in capsys.readouterr().out


def test_the_paper_can_be_read_per_account(db: Database, world: World) -> None:
    """Whose paper keeps coming back is the account question, not the month's."""
    _cheque(db, world, reference="CHQ-C1", amount="30.00")
    _cheque(db, world, reference="CHQ-C2", amount="20.00")
    payload = cheque_flow(db)
    account = payload["by_customer"][0]
    assert account["customer"] == world.customer
    assert account["cheques"] == 2
    assert account["received"] == "50.00"


def test_the_account_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    _cheque(db, world, reference="CHQ-C3", amount="30.00")
    assert main(["--db", str(db.path), "report", "cheque-flow", "--by-customer"]) == 0
    assert world.customer in capsys.readouterr().out
