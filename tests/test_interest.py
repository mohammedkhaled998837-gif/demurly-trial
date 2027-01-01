"""Late payment interest: counted from the due date, on what is still open."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain import interest
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.registry import update_customer_terms
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def _issued_invoice(db: Database, world: World) -> dict:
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


def _thirty_days_late(invoice: dict) -> str:
    from demurly.domain.dates import add_days, format_date, parse_date

    return format_date(add_days(parse_date(invoice["due_on"], field="due_on"), 30))


def test_interest_is_simple_and_counted_from_the_due_date(db: Database, world: World) -> None:
    invoice = _issued_invoice(db, world)
    payload = interest.late_interest(db, as_of=_thirty_days_late(invoice), annual_rate_bp=1800)
    assert payload["invoice_count"] == 1
    row = payload["invoices"][0]
    assert row["days_late"] == 30
    assert row["balance"] == "30.00"
    assert row["interest"] == "0.44"
    assert payload["total_interest"] == "0.44"
    assert payload["rate"] == "18.00%"


def test_an_invoice_that_is_not_yet_due_accrues_nothing(db: Database, world: World) -> None:
    invoice = _issued_invoice(db, world)
    payload = interest.late_interest(db, as_of=invoice["issued_on"], annual_rate_bp=1800)
    assert payload["invoices"] == []
    assert payload["total_interest"] == "0.00"


def test_interest_stops_at_the_void_day(db: Database, world: World) -> None:
    from demurly.domain.invoices import void_invoice

    invoice = _issued_invoice(db, world)
    void_invoice(db, actor="billing", number=invoice["number"], reason="raised twice")
    payload = interest.late_interest(db, as_of=_thirty_days_late(invoice), annual_rate_bp=1800)
    assert payload["total_interest"] == "0.44"
    assert interest.late_interest(db, as_of="2027-01-01", annual_rate_bp=1800)["invoices"] == []


def test_a_credited_invoice_accrues_on_the_rest(db: Database, world: World) -> None:
    from demurly.domain.invoice_adjustments import credit_invoice

    invoice = _issued_invoice(db, world)
    day = _thirty_days_late(invoice)
    credit_invoice(
        db,
        actor="billing",
        number=invoice["number"],
        issued_on="2026-01-30",
        amount="10.00",
        reason="one day was charged twice",
    )
    payload = interest.late_interest(db, as_of=day, annual_rate_bp=1800)
    assert payload["invoices"][0]["balance"] == "20.00"
    assert payload["invoices"][0]["interest"] == "0.30"


@pytest.mark.parametrize("rate", [0, -100, 10_001])
def test_an_unusable_rate_is_refused(db: Database, world: World, rate: int) -> None:
    with pytest.raises(DemurlyError) as caught:
        interest.late_interest(db, as_of="2026-02-23", annual_rate_bp=rate)
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_the_day_asked_about_must_be_a_date(db: Database, world: World) -> None:
    with pytest.raises(DemurlyError):
        interest.late_interest(db, as_of="23/02/2026", annual_rate_bp=1800)


def test_the_report_says_what_is_already_billed(db: Database, world: World) -> None:
    from demurly.domain.interest_billing import charge_interest

    invoice = _issued_invoice(db, world)
    from demurly.domain.dates import add_days, format_date, parse_date

    due = parse_date(invoice["due_on"], field="due_on")
    day = format_date(add_days(due, 30))
    before = interest.late_interest(db, as_of=day, annual_rate_bp=1800)
    assert before["customers"][0]["unbilled"] == "0.44"
    assert before["customers"][0]["billed"] == "0.00"

    charge_interest(db, actor="billing", as_of=day, annual_rate_bp=1800)
    after = interest.late_interest(db, as_of=day, annual_rate_bp=1800)
    assert after["customers"][0]["accrued"] == "0.44"
    assert after["customers"][0]["billed"] == "0.44"
    assert after["customers"][0]["unbilled"] == "0.00"


def test_the_unbilled_figure_grows_after_the_billing_day(db: Database, world: World) -> None:
    from demurly.domain.dates import add_days, format_date, parse_date
    from demurly.domain.interest_billing import charge_interest

    invoice = _issued_invoice(db, world)
    due = parse_date(invoice["due_on"], field="due_on")
    first = format_date(add_days(due, 30))
    charge_interest(db, actor="billing", as_of=first, annual_rate_bp=1800)
    later = interest.late_interest(db, as_of=format_date(add_days(due, 60)), annual_rate_bp=1800)
    assert later["customers"][0]["accrued"] == "0.89"
    assert later["customers"][0]["billed"] == "0.44"
    assert later["customers"][0]["unbilled"] == "0.45"


def test_a_grace_period_delays_when_interest_starts(db: Database, world: World) -> None:
    from demurly.domain.dates import add_days, format_date, parse_date

    invoice = _issued_invoice(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, interest_grace_days=10)
    due = parse_date(invoice["due_on"], field="due_on")
    inside = interest.late_interest(db, as_of=format_date(add_days(due, 5)), annual_rate_bp=1800)
    assert inside["invoices"] == []
    after = interest.late_interest(db, as_of=format_date(add_days(due, 40)), annual_rate_bp=1800)
    assert after["invoices"][0]["grace_days"] == 10
    assert after["invoices"][0]["days_late"] == 30
    assert after["invoices"][0]["interest"] == "0.44"


def test_a_grace_period_out_of_range_is_refused(db: Database, world: World) -> None:
    with pytest.raises(DemurlyError) as caught:
        update_customer_terms(db, actor="credit", code=world.customer, interest_grace_days=400)
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_the_report_uses_each_contracts_rate_when_none_is_given(db: Database, world: World) -> None:
    _issued_invoice(db, world)
    update_customer_terms(db, actor="credit", code=world.customer, interest_bp=1800)
    payload = interest.late_interest(db, as_of="2026-06-30")
    assert payload["rate"] == "per contract"
    assert payload["invoices"][0]["rate"] == "18.00%"
    assert payload["invoices"][0]["interest"] != "0.00"


def test_a_customer_whose_contract_charges_nothing_is_left_out(db: Database, world: World) -> None:
    _issued_invoice(db, world)
    payload = interest.late_interest(db, as_of="2026-06-30")
    assert payload["invoices"] == []
    assert payload["total_interest"] == "0.00"


def test_the_interest_report_answers_for_one_customer(db: Database, world: World) -> None:
    """A controller asking about one account should not read the whole book."""
    invoice = _issued_invoice(db, world)
    as_of = _thirty_days_late(invoice)
    mine = interest.late_interest(
        db, as_of=as_of, annual_rate_bp=1800, customer_code=world.customer
    )
    assert mine["customer"] == world.customer
    assert mine["invoice_count"] == 1
    assert mine["total_interest"] == "0.44"
    nobody = interest.late_interest(db, as_of=as_of, annual_rate_bp=1800, customer_code="NOBODY")
    assert nobody["invoices"] == []
    assert nobody["total_interest"] == "0.00"


def test_the_interest_command_takes_the_customer_flag(tmp_path, capsys) -> None:
    """The flag reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "interest", "--customer", "ACME"]) == 0
    assert "customer\tACME" in capsys.readouterr().out


def test_the_report_carries_the_unbilled_interest(db: Database, world: World) -> None:
    """Interest nobody has billed is money the desk is owed and has not asked for."""
    invoice = _issued_invoice(db, world)
    payload = interest.late_interest(db, as_of=_thirty_days_late(invoice), annual_rate_bp=1800)
    assert payload["unbilled_interest"] == payload["total_interest"]
    assert payload["unbilled_interest_cents"] == 44


def test_the_by_customer_view_answers_with_one_row(db: Database, world: World) -> None:
    """A controller reads the customer line, not every invoice behind it."""
    invoice = _issued_invoice(db, world)
    payload = interest.late_interest(db, as_of=_thirty_days_late(invoice), annual_rate_bp=1800)
    assert [row["customer"] for row in payload["customers"]] == [world.customer]
    assert payload["customers"][0]["accrued"] == "0.44"


def test_the_interest_command_takes_the_by_customer_flag(tmp_path, capsys) -> None:
    """The flag reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "interest", "--by-customer"]) == 0
    out = capsys.readouterr().out
    assert "unbilled_interest\t0.00" in out
    assert "due_on" not in out


def test_the_interest_table_can_be_written_as_csv(db: Database, world: World, tmp_path) -> None:
    """The month-end pack needs the figure in a file, not a screen."""
    import csv

    from demurly.domain.csv_export import export_interest

    invoice = _issued_invoice(db, world)
    path = tmp_path / "interest.csv"
    result = export_interest(db, path=path, as_of=_thirty_days_late(invoice), rate="18.00")
    assert result["rows"] == 1
    assert result["total_interest"] == "0.44"
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["customer"] == world.customer
    assert rows[0]["accrued"] == "0.44"


def test_the_interest_export_runs_from_the_parser(tmp_path, capsys) -> None:
    """The export command answers through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    out = tmp_path / "interest.csv"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert (
        main(["--db", str(db), "export", "interest", "--as-of", "2026-02-20", "--file", str(out)])
        == 0
    )
    assert out.exists()
    assert "rows\t0" in capsys.readouterr().out
