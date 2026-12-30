"""When the money owed is due to arrive, week by week."""

from __future__ import annotations

from datetime import date

import pytest

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.cashflow import cashflow, week_start
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def _bill(db: Database, world: World, *, issued_on: str) -> dict:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    return create_invoice(
        db, actor="desk", customer_code=world.customer, issued_on=issued_on
    ).invoice


def test_the_week_starts_on_a_monday() -> None:
    """Every bucket has to line up with the week a desk plans."""
    assert week_start(date(2026, 3, 4)) == date(2026, 3, 2)
    assert week_start(date(2026, 3, 2)) == date(2026, 3, 2)


def test_an_invoice_lands_in_the_week_it_falls_due(db: Database, world: World) -> None:
    """The cashier reads the week, not the invoice list."""
    invoice = _bill(db, world, issued_on="2026-01-24")
    payload = cashflow(db, as_of="2026-01-25", weeks=12)
    assert payload["total"] == "30.00"
    weeks = {row["week_start"]: row for row in payload["weeks_rows"]}
    due_week = week_start(date.fromisoformat(invoice["due_on"])).isoformat()
    assert weeks[due_week]["invoices"] == 1
    assert weeks[due_week]["amount"] == "30.00"


def test_money_already_past_due_lands_in_the_first_week(db: Database, world: World) -> None:
    """Late money is the most certain to need chasing, so it leads the plan."""
    _bill(db, world, issued_on="2026-01-24")
    payload = cashflow(db, as_of="2026-06-01", weeks=2)
    assert payload["weeks_rows"][0]["amount"] == "30.00"


def test_an_invoice_further_out_than_the_window_is_kept_as_later(
    db: Database, world: World
) -> None:
    """Nothing may fall out of the plan just because it is far away."""
    _bill(db, world, issued_on="2026-01-24")
    payload = cashflow(db, as_of="2026-01-25", weeks=1)
    assert payload["weeks_rows"][-1]["week_start"] == "later"
    assert payload["weeks_rows"][-1]["amount"] == "30.00"


def test_a_window_of_no_weeks_is_refused(db: Database, world: World) -> None:
    """A plan with no weeks is not a plan."""
    ship(db, world)
    with pytest.raises(DemurlyError) as caught:
        cashflow(db, as_of="2026-01-25", weeks=0)
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_the_plan_can_answer_for_one_customer(db: Database, world: World) -> None:
    """A controller asking about one account should not read the whole book."""
    _bill(db, world, issued_on="2026-01-24")
    mine = cashflow(db, as_of="2026-01-25", customer_code=world.customer.lower())
    assert mine["customer"] == world.customer
    assert mine["total"] == "30.00"
    nobody = cashflow(db, as_of="2026-01-25", customer_code="NOBODY")
    assert nobody["total"] == "0.00"


def test_the_cashflow_command_prints_the_weeks(tmp_path, capsys) -> None:
    """The parser carries the window through to the plan."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "cashflow", "--weeks", "4"]) == 0
    out = capsys.readouterr().out
    assert "week_start" in out
    assert "total\t0.00" in out


def test_the_plan_can_be_written_as_csv(db: Database, world: World, tmp_path) -> None:
    """A manager takes the plan into a call, so it has to be a file."""
    import csv

    from demurly.domain.csv_export_desk import export_cashflow

    _bill(db, world, issued_on="2026-01-24")
    path = tmp_path / "plan.csv"
    result = export_cashflow(db, path=path, as_of="2026-01-25", weeks=4)
    assert result["rows"] == 5
    assert result["total"] == "30.00"
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["week_start"] == "2026-01-19"
    assert rows[-1]["week_start"] == "later"
    assert rows[-1]["amount"] == "30.00"


def test_the_export_command_writes_the_plan(tmp_path, capsys) -> None:
    """The parser carries the file path through to the written CSV."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    out = tmp_path / "plan.csv"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db),
                "export",
                "cashflow",
                "--as-of",
                "2026-01-25",
                "--weeks",
                "4",
                "--file",
                str(out),
            ]
        )
        == 0
    )
    assert out.exists()
    assert "rows\t4" in capsys.readouterr().out


def test_the_plan_can_show_what_customers_promised(db: Database, world: World) -> None:
    """A week the promise covers is a week the cashier can stop worrying about."""
    from demurly.domain.promises import promise_payment

    invoice = _bill(db, world, issued_on="2026-01-24")
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-01-28",
        amount="30.00",
    )
    payload = cashflow(db, as_of="2026-01-25", weeks=4, with_promises=True)
    assert payload["with_promises"] is True
    week = next(row for row in payload["weeks_rows"] if row["week_start"] == "2026-01-26")
    assert week["promised"] == "30.00"
    quiet = cashflow(db, as_of="2026-01-25", weeks=4)
    assert "promised" not in quiet["weeks_rows"][0]
    assert quiet["with_promises"] is False


def test_a_promise_past_the_window_does_not_leak_into_it(db: Database, world: World) -> None:
    """Money promised for a week outside the plan is not this plan's money."""
    from demurly.domain.promises import promise_payment

    invoice = _bill(db, world, issued_on="2026-01-24")
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-04-01",
        amount="30.00",
    )
    payload = cashflow(db, as_of="2026-01-25", weeks=2, with_promises=True)
    assert {row["promised"] for row in payload["weeks_rows"]} == {"0.00"}


def test_the_cashflow_command_takes_the_promises_flag(tmp_path, capsys) -> None:
    """The flag reaches the plan through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "cashflow", "--weeks", "2", "--promises"]) == 0
    assert "promised" in capsys.readouterr().out


def test_a_plan_lands_in_the_weeks_its_parts_are_due(db: Database, world: World) -> None:
    """A forecast that put a planned invoice in one week would invent money."""
    from conftest import ship
    from demurly.domain.instalments import create_plan
    from demurly.domain.invoices import create_invoice
    from demurly.domain.period_admin import compute_period
    from demurly.specs.enums import ChargeKind

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    invoice = create_invoice(
        db, actor="desk", customer_code=world.customer, issued_on="2026-01-24"
    ).invoice
    create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-02",
        interval_days=28,
    )
    without = cashflow(db, as_of="2026-02-20", weeks=8)
    with_plans = cashflow(db, as_of="2026-02-20", weeks=8, with_plans=True)
    assert without["total_cents"] == with_plans["total_cents"] == 3000
    assert with_plans["planned_cents"] == 3000
    weeks = {row["week_start"]: row["planned_cents"] for row in with_plans["weeks_rows"]}
    assert weeks.get("2026-03-02") == 1500
    assert weeks.get("2026-03-30") == 1500
    assert sum(row["amount_cents"] for row in with_plans["weeks_rows"]) == 0


def test_a_cancelled_plan_leaves_the_invoice_where_it_was(db: Database, world: World) -> None:
    """A cancelled plan is not a forecast, so the invoice falls back to its own week."""
    from conftest import ship
    from demurly.domain.instalments import cancel_plan, create_plan
    from demurly.domain.invoices import create_invoice
    from demurly.domain.period_admin import compute_period
    from demurly.specs.enums import ChargeKind

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    invoice = create_invoice(
        db, actor="desk", customer_code=world.customer, issued_on="2026-01-24"
    ).invoice
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-02",
    )
    cancel_plan(
        db,
        actor="credit-control",
        plan_id=plan["plan_id"],
        reason="customer stopped answering",
        cancelled_on="2026-02-19",
    )
    payload = cashflow(db, as_of="2026-02-20", weeks=8, with_plans=True)
    assert payload["planned_cents"] == 0
    assert sum(row["amount_cents"] for row in payload["weeks_rows"]) == 3000


def test_the_paper_in_the_drawer_shows_next_to_the_money(db: Database, world: World) -> None:
    """A week whose money is already sitting in the drawer is a week to leave alone."""
    from demurly.domain.cheques import register_cheque

    invoice = _bill(db, world, issued_on="2026-01-24")
    register_cheque(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-20",
        due_on=str(invoice["due_on"]),
        amount="40.00",
        reference="CHQ-W1",
    )
    payload = cashflow(db, as_of="2026-01-24", weeks=8, with_cheques=True)
    week = next(row for row in payload["weeks_rows"] if row["invoices"])
    assert week["cheques"] == "40.00"
    assert week["net_cents"] == max(0, int(week["amount_cents"]) - 4000)
    assert payload["cheques"] == "40.00"


def test_a_cleared_cheque_is_money_and_not_paper(db: Database, world: World) -> None:
    """The forecast shows what is still in the drawer, not what already cleared."""
    from demurly.domain.cheques import clear_cheque, register_cheque

    invoice = _bill(db, world, issued_on="2026-01-24")
    cheque = register_cheque(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-20",
        due_on=str(invoice["due_on"]),
        amount="20.00",
        reference="CHQ-W2",
    )
    clear_cheque(db, actor="cashier", cheque_id=int(cheque["id"]), cleared_on="2026-02-01")
    payload = cashflow(db, as_of="2026-02-02", weeks=8, with_cheques=True)
    assert payload["cheques_cents"] == 0


def test_the_cheque_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    _bill(db, world, issued_on="2026-01-24")
    assert main(["--db", str(db.path), "report", "cashflow", "--cheques"]) == 0
    out = capsys.readouterr().out
    assert "cheques" in out
