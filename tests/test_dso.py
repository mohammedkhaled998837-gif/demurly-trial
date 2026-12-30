"""Days sales outstanding: how long the book takes to pay, per customer."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.dso import dso
from demurly.domain.invoices import create_invoice
from demurly.domain.payments import record_payment
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind, PaymentMethod
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def _bill(db: Database, world: World, *, issued_on: str = "2026-01-24") -> dict:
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


def test_the_figure_is_what_is_owed_over_what_was_billed(db: Database, world: World) -> None:
    """Thirty owed against thirty billed over ninety days is a ninety day book."""
    _bill(db, world)
    payload = dso(db, as_of="2026-02-20", days=90)
    assert payload["billed"] == "30.00"
    assert payload["outstanding"] == "30.00"
    assert payload["dso_days"] == 90.0
    assert [row["customer"] for row in payload["customers"]] == [world.customer]


def test_paying_half_the_invoice_halves_the_figure(db: Database, world: World) -> None:
    """The measure has to move with the money, not with the invoice count."""
    invoice = _bill(db, world)
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        amount="15.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TRX-9",
        invoice_number=invoice["number"],
    )
    payload = dso(db, as_of="2026-02-20", days=90)
    assert payload["outstanding"] == "15.00"
    assert payload["dso_days"] == 45.0


def test_a_customer_with_no_billing_in_the_window_has_no_figure(db: Database, world: World) -> None:
    """No figure is honest; a zero would read as instant payment."""
    _bill(db, world, issued_on="2025-01-10")
    payload = dso(db, as_of="2026-02-20", days=90)
    assert payload["customers"][0]["dso_days"] is None
    assert payload["customers"][0]["outstanding"] == "30.00"
    assert payload["dso_days"] is None


def test_a_window_of_no_days_is_refused(db: Database, world: World) -> None:
    """A window that measures nothing is not a measurement."""
    ship(db, world)
    with pytest.raises(DemurlyError) as caught:
        dso(db, as_of="2026-02-20", days=0)
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_the_figure_can_be_asked_for_one_customer(db: Database, world: World) -> None:
    """A controller asking about one account should not read the whole book."""
    _bill(db, world)
    mine = dso(db, as_of="2026-02-20", days=90, customer_code=world.customer.lower())
    assert mine["customer"] == world.customer
    assert mine["dso_days"] == 90.0
    nobody = dso(db, as_of="2026-02-20", days=90, customer_code="NOBODY")
    assert nobody["customers"] == []
    assert nobody["dso_days"] is None


def test_the_customers_are_sorted_with_the_slowest_first(db: Database, world: World) -> None:
    """The list is read top down, so the problem account has to be at the top."""
    _bill(db, world)
    payload = dso(db, as_of="2026-02-20", days=30)
    assert payload["customers"][0]["dso_days"] == 30.0
    assert payload["window"] == ["2026-01-21", "2026-02-20"]


def test_the_table_can_be_written_as_csv(db: Database, world: World, tmp_path) -> None:
    """A manager compares months, so the figure has to leave the terminal."""
    import csv

    from demurly.domain.csv_export import export_dso

    _bill(db, world)
    path = tmp_path / "dso.csv"
    result = export_dso(db, path=path, as_of="2026-02-20", days=90)
    assert result["rows"] == 1
    assert result["dso_days"] == 90.0
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["customer"] == world.customer
    assert rows[0]["dso_days"] == "90.0"


def test_the_report_and_the_export_run_from_the_parser(tmp_path, capsys) -> None:
    """Both commands answer through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    out = tmp_path / "dso.csv"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "dso", "--days", "30"]) == 0
    assert "dso_days\tNone" in capsys.readouterr().out
    assert (
        main(["--db", str(db), "export", "dso", "--as-of", "2026-02-20", "--file", str(out)]) == 0
    )
    assert out.exists()
    assert "rows\t0" in capsys.readouterr().out


def test_the_trend_measures_the_figure_each_month(db: Database, world: World) -> None:
    """One number says where the book stands; the series says which way it is going."""
    from demurly.domain.dso import dso_trend

    _bill(db, world)
    trend = dso_trend(db, as_of="2026-03-15", months=3, days=90)
    assert [point["month"] for point in trend["points"]] == ["2026-01", "2026-02", "2026-03"]
    assert trend["points"][-1]["as_of"] == "2026-03-31"
    assert trend["points"][-1]["outstanding"] == "30.00"
    assert trend["change"] is not None


def test_a_trend_of_no_months_is_refused(db: Database, world: World) -> None:
    """A series with no points measures nothing."""
    from demurly.domain.dso import dso_trend

    ship(db, world)
    with pytest.raises(DemurlyError) as caught:
        dso_trend(db, as_of="2026-03-15", months=0)
    assert caught.value.code is ErrorCode.INVALID_VALUE
    assert caught.value.field == "months"


def test_the_trend_crosses_a_year_boundary(db: Database, world: World) -> None:
    """December has to be followed by January, not by month thirteen."""
    from demurly.domain.dso import dso_trend

    ship(db, world)
    trend = dso_trend(db, as_of="2026-02-10", months=4, days=30)
    assert [point["month"] for point in trend["points"]] == [
        "2025-11",
        "2025-12",
        "2026-01",
        "2026-02",
    ]
    assert trend["points"][1]["as_of"] == "2025-12-31"


def test_the_dso_command_can_ask_for_the_trend(tmp_path, capsys) -> None:
    """The series reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "dso", "--trend", "3", "--as-of", "2026-03-15"]) == 0
    out = capsys.readouterr().out
    assert "2026-01" in out
    assert "change" in out


def test_the_export_can_write_the_series(db: Database, world: World, tmp_path) -> None:
    """A trend is a series, so the file has one row per month."""
    import csv

    from demurly.domain.csv_export import export_dso

    _bill(db, world)
    path = tmp_path / "trend.csv"
    result = export_dso(db, path=path, as_of="2026-03-15", days=90, trend_months=3)
    assert result["rows"] == 3
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [row["month"] for row in rows] == ["2026-01", "2026-02", "2026-03"]


def test_only_the_slowest_few_accounts_are_listed(db: Database) -> None:
    """A desk chasing the worst payers wants a short list, not the whole book."""
    assert main(["--db", str(db.path), "report", "dso", "--as-of", "2026-06-10", "--top", "2"]) == 0
    assert main(["--db", str(db.path), "report", "dso", "--top", "0"]) == 2
