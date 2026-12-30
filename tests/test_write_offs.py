"""Write-offs: a balance the desk stops chasing, kept apart from credit notes."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain import credit_reporting, reporting
from demurly.domain.invoice_adjustments import write_off_invoice
from demurly.domain.invoices import create_invoice, invoice_view
from demurly.domain.money import format_cents
from demurly.domain.period_admin import compute_period
from demurly.domain.statement import statement as customer_statement
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def _invoice(db: Database, world: World) -> dict:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    return create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    ).invoice


def test_a_partial_write_off_leaves_the_rest_open(db: Database, world: World) -> None:
    invoice = _invoice(db, world)
    view = write_off_invoice(
        db,
        actor="credit-control",
        number=invoice["number"],
        written_on="2026-06-30",
        amount="10.00",
        reason="customer went into liquidation",
    )
    assert view["written_off_cents"] == 1000
    assert view["outstanding_cents"] == 2000
    assert view["invoice"]["status"] == "partially_paid"


def test_a_full_write_off_closes_the_invoice_as_written_off(db: Database, world: World) -> None:
    invoice = _invoice(db, world)
    view = write_off_invoice(
        db,
        actor="credit-control",
        number=invoice["number"],
        written_on="2026-06-30",
        amount="30.00",
        reason="uncollectible",
    )
    assert view["invoice"]["status"] == "written_off"
    assert view["outstanding_cents"] == 0
    statement = customer_statement(db, customer_code=world.customer, as_of="2026-07-01")
    assert statement["outstanding_cents"] == 0
    assert statement["invoices"] == []


def test_a_write_off_cannot_exceed_the_open_balance(db: Database, world: World) -> None:
    invoice = _invoice(db, world)
    with pytest.raises(DemurlyError) as caught:
        write_off_invoice(
            db,
            actor="credit-control",
            number=invoice["number"],
            written_on="2026-06-30",
            amount="30.01",
            reason="too much",
        )
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_a_write_off_on_a_void_invoice_is_refused(db: Database, world: World) -> None:
    from demurly.domain.invoices import void_invoice

    invoice = _invoice(db, world)
    void_invoice(db, actor="billing", number=invoice["number"], reason="raised twice")
    with pytest.raises(DemurlyError) as caught:
        write_off_invoice(
            db,
            actor="credit-control",
            number=invoice["number"],
            written_on="2026-06-30",
            amount="5.00",
            reason="nothing to write off",
        )
    assert caught.value.code is ErrorCode.INVOICE_STATE


def test_a_write_off_is_listed_apart_from_a_credit_note(db: Database, world: World) -> None:
    from demurly.domain.invoice_adjustments import credit_invoice

    invoice = _invoice(db, world)
    credit_invoice(
        db,
        actor="billing",
        number=invoice["number"],
        issued_on="2026-02-01",
        amount="5.00",
        reason="billed in error",
    )
    write_off_invoice(
        db,
        actor="credit-control",
        number=invoice["number"],
        written_on="2026-06-30",
        amount="5.00",
        reason="uncollectible",
    )
    view = invoice_view(db, invoice["number"])
    assert view["credited_cents"] == 500
    assert view["written_off_cents"] == 500
    assert view["outstanding_cents"] == 2000
    assert len(view["credit_notes"]) == 1
    assert len(view["write_offs"]) == 1
    assert format_cents(view["outstanding_cents"]) == "20.00"


def test_the_overdue_report_ignores_a_written_off_balance(db: Database, world: World) -> None:
    invoice = _invoice(db, world)
    write_off_invoice(
        db,
        actor="credit-control",
        number=invoice["number"],
        written_on="2026-06-30",
        amount="30.00",
        reason="uncollectible",
    )
    overdue = reporting.overdue(db, as_of="2026-07-01")
    assert overdue["invoices"] == []


def test_the_doctor_accepts_a_written_off_invoice(db: Database, world: World) -> None:
    from demurly.domain.admin import diagnose

    invoice = _invoice(db, world)
    write_off_invoice(
        db,
        actor="credit-control",
        number=invoice["number"],
        written_on="2026-06-30",
        amount="30.00",
        reason="uncollectible",
    )
    assert diagnose(db)["ok"] is True


def test_the_write_off_report_totals_what_was_given_up(db: Database, world: World) -> None:
    invoice = _invoice(db, world)
    write_off_invoice(
        db,
        actor="credit-control",
        number=invoice["number"],
        written_on="2026-06-30",
        amount="30.00",
        reason="uncollectible",
    )
    payload = credit_reporting.write_offs(db)
    assert payload["total"] == "30.00"
    assert payload["write_offs"][0]["customer"] == world.customer
    assert payload["write_offs"][0]["actor"] == "credit-control"


def test_the_person_who_raised_the_invoice_cannot_give_the_money_up(
    db: Database, world: World
) -> None:
    invoice = _invoice(db, world)
    with pytest.raises(DemurlyError) as caught:
        write_off_invoice(
            db,
            actor="billing",
            number=invoice["number"],
            written_on="2026-02-10",
            amount="10.00",
            reason="the customer will not pay",
        )
    assert caught.value.code is ErrorCode.INVOICE_STATE
    assert invoice_view(db, invoice["number"])["outstanding_cents"] == 3000


def test_a_second_person_can_write_the_balance_off(db: Database, world: World) -> None:
    invoice = _invoice(db, world)
    view = write_off_invoice(
        db,
        actor="controller",
        number=invoice["number"],
        written_on="2026-02-10",
        amount="10.00",
        reason="the customer will not pay",
    )
    assert view["outstanding_cents"] == 2000


def test_the_write_off_report_can_answer_for_a_window(db: Database, world: World) -> None:
    """A month's figure has to be the month's, not a running total."""
    invoice = _invoice(db, world)
    write_off_invoice(
        db,
        actor="credit-control",
        number=invoice["number"],
        written_on="2026-06-30",
        amount="30.00",
        reason="uncollectible",
    )
    inside = credit_reporting.write_offs(db, start_on="2026-06-01", end_on="2026-06-30")
    assert inside["total"] == "30.00"
    assert inside["window"] == ["2026-06-01", "2026-06-30"]
    assert credit_reporting.write_offs(db, start_on="2026-07-01")["write_offs"] == []
    assert credit_reporting.write_offs(db, end_on="2026-06-29")["total"] == "0.00"
    assert credit_reporting.write_offs(db)["window"] is None


def test_the_write_off_command_takes_the_window(tmp_path, capsys) -> None:
    """The window reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert (
        main(
            ["--db", str(db), "report", "write-offs", "--from", "2026-06-01", "--to", "2026-06-30"]
        )
        == 0
    )
    assert "total\t0.00" in capsys.readouterr().out


def test_the_report_says_which_customer_the_money_was_given_up_for(
    db: Database, world: World
) -> None:
    """A manager reads the account line before agreeing to give up another pound."""
    invoice = _invoice(db, world)
    write_off_invoice(
        db,
        actor="credit-control",
        number=invoice["number"],
        written_on="2026-06-30",
        amount="30.00",
        reason="uncollectible",
    )
    payload = credit_reporting.write_offs(db)
    assert [row["customer"] for row in payload["by_customer"]] == [world.customer]
    assert payload["by_customer"][0]["amount"] == "30.00"
    assert payload["by_customer"][0]["write_offs"] == 1


def test_the_money_given_up_groups_by_why(db: Database, world: World) -> None:
    """A manager asks why the desk is giving money up, not only where."""
    invoice = _invoice(db, world)
    write_off_invoice(
        db,
        actor="credit-control",
        number=invoice["number"],
        written_on="2026-06-30",
        amount="10.00",
        reason="customer went into liquidation",
    )
    payload = credit_reporting.write_offs(db)
    reason = payload["by_reason"][0]
    assert reason["reason"] == "customer went into liquidation"
    assert reason["write_offs"] == 1
    assert reason["customers"] == 1
    assert reason["amount_cents"] == 1000


def test_a_reason_typed_twice_stays_one_row(db: Database, world: World) -> None:
    """The same reason in two spellings of the same words is one finding, not two."""
    invoice = _invoice(db, world)
    for amount in ("10.00", "5.00"):
        write_off_invoice(
            db,
            actor="credit-control",
            number=invoice["number"],
            written_on="2026-06-30",
            amount=amount,
            reason="Uncollectible",
        )
    payload = credit_reporting.write_offs(db)
    assert len(payload["by_reason"]) == 1
    assert payload["by_reason"][0]["write_offs"] == 2
    assert payload["by_reason"][0]["amount_cents"] == 1500


def test_the_reason_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    from demurly.cli.main import main

    invoice = _invoice(db, world)
    write_off_invoice(
        db,
        actor="credit-control",
        number=invoice["number"],
        written_on="2026-06-30",
        amount="10.00",
        reason="uncollectible",
    )
    assert main(["--db", str(db.path), "report", "write-offs", "--by-reason"]) == 0
    assert "uncollectible" in capsys.readouterr().out


def test_the_money_given_up_is_shown_month_by_month(db: Database, world: World) -> None:
    """A month where the desk gave up twice as much is a month to explain."""
    invoice = _invoice(db, world)
    write_off_invoice(
        db,
        actor="credit-control",
        number=invoice["number"],
        written_on="2026-06-30",
        amount="10.00",
        reason="uncollectible",
    )
    payload = credit_reporting.write_offs(db)
    month = payload["by_month"][0]
    assert month["month"] == "2026-06"
    assert month["write_offs"] == 1
    assert month["amount_cents"] == 1000


def test_the_month_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    from demurly.cli.main import main

    invoice = _invoice(db, world)
    write_off_invoice(
        db,
        actor="credit-control",
        number=invoice["number"],
        written_on="2026-06-30",
        amount="10.00",
        reason="uncollectible",
    )
    assert main(["--db", str(db.path), "report", "write-offs", "--by-month"]) == 0
    assert "2026-06" in capsys.readouterr().out


def test_the_money_given_up_says_who_signed_it_off(db: Database, world: World) -> None:
    """Giving up a balance is a decision with a name on it."""
    invoice = _invoice(db, world)
    write_off_invoice(
        db,
        actor="credit-control",
        number=invoice["number"],
        written_on="2026-06-30",
        amount="10.00",
        reason="uncollectible",
    )
    payload = credit_reporting.write_offs(db)
    assert payload["by_actor"][0]["actor"] == "credit-control"
    assert payload["by_actor"][0]["write_offs"] == 1


def test_the_actor_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    from demurly.cli.main import main

    invoice = _invoice(db, world)
    write_off_invoice(
        db,
        actor="credit-control",
        number=invoice["number"],
        written_on="2026-06-30",
        amount="10.00",
        reason="uncollectible",
    )
    assert main(["--db", str(db.path), "report", "write-offs", "--by-actor"]) == 0
    assert "credit-control" in capsys.readouterr().out
