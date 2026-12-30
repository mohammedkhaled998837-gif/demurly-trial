"""Invoices the money did not finish paying: the quiet balance on the book."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain.invoices import create_invoice
from demurly.domain.payments import record_payment
from demurly.domain.period_admin import compute_period
from demurly.domain.promises import promise_payment
from demurly.domain.shortfalls import shortfalls
from demurly.specs.enums import ChargeKind, PaymentMethod
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def _invoice(db: Database, world: World, *, issued_on: str = "2026-01-24") -> dict:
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


def _part_pay(db: Database, world: World, *, amount: str = "10.00", on: str = "2026-02-10") -> None:
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on=on,
        amount=amount,
        method=PaymentMethod.BANK_TRANSFER,
        reference="TRX-1",
    )


def test_an_invoice_paid_in_full_is_not_a_shortfall(db: Database, world: World) -> None:
    """The report is the gap, so a settled invoice is not in it."""
    _invoice(db, world)
    _part_pay(db, world, amount="30.00")
    assert shortfalls(db, as_of="2026-06-30")["invoices"] == []


def test_an_unpaid_invoice_is_not_a_shortfall_either(db: Database, world: World) -> None:
    """Nothing arrived at all, which is the overdue report's job."""
    _invoice(db, world)
    assert shortfalls(db, as_of="2026-06-30")["invoices"] == []


def test_a_part_paid_invoice_shows_the_gap(db: Database, world: World) -> None:
    """Ten of thirty arrived: the twenty is the quiet balance."""
    _invoice(db, world)
    _part_pay(db, world)
    payload = shortfalls(db, as_of="2026-06-30")
    assert payload["count"] == 1
    row = payload["invoices"][0]
    assert row["total"] == "30.00"
    assert row["paid"] == "10.00"
    assert row["gap"] == "20.00"
    assert row["paid_pct"] == 33.3
    assert row["last_payment_on"] == "2026-02-10"
    assert row["days_since_payment"] == 140
    assert payload["gap"] == "20.00"


def test_a_promise_covers_part_of_the_gap(db: Database, world: World) -> None:
    """A promise is the difference between a plan and a silence."""
    invoice = _invoice(db, world)
    _part_pay(db, world)
    promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-06-01",
        amount="10.00",
    )
    row = shortfalls(db, as_of="2026-06-30")["invoices"][0]
    assert row["promised"] == "10.00"
    assert row["uncovered"] == "10.00"


def test_the_report_can_wait_for_the_gap_to_age(db: Database, world: World) -> None:
    """An invoice part-paid yesterday is a customer in the middle of paying."""
    _invoice(db, world)
    _part_pay(db, world, on="2026-06-25")
    assert shortfalls(db, as_of="2026-06-30", min_days=30)["count"] == 0
    assert shortfalls(db, as_of="2026-06-30", min_days=2)["count"] == 1


def test_the_report_can_ignore_the_small_gaps(db: Database, world: World) -> None:
    """A controller with forty invoices reads the ones worth a call."""
    _invoice(db, world)
    _part_pay(db, world)
    assert shortfalls(db, as_of="2026-06-30", min_amount_cents=5_000)["count"] == 0
    assert shortfalls(db, as_of="2026-06-30", min_amount_cents=1_000)["count"] == 1


def test_a_negative_window_is_refused(db: Database, world: World) -> None:
    """A window that ends before it starts would quietly show nothing."""
    with pytest.raises(DemurlyError) as refused:
        shortfalls(db, as_of="2026-06-30", min_days=-1)
    assert refused.value.code is ErrorCode.INVALID_VALUE
    with pytest.raises(DemurlyError):
        shortfalls(db, as_of="2026-06-30", min_amount_cents=-1)


def test_the_shortfalls_run_from_the_parser(db: Database, world: World, capsys) -> None:
    """The command answers with the gap and how much of it nobody promised."""
    from demurly.cli.main import main

    _invoice(db, world)
    _part_pay(db, world)
    capsys.readouterr()
    assert main(["--db", str(db.path), "report", "shortfalls", "--as-of", "2026-06-30"]) == 0
    out = capsys.readouterr().out
    assert "gap\t20.00" in out
    assert "uncovered\t20.00" in out
    assert world.customer in out


def test_the_shortfalls_can_be_written_as_csv(db: Database, world: World, tmp_path) -> None:
    """The cashier reconciles the bank statement against this file."""
    import csv

    from demurly.domain.csv_export_credit import export_shortfalls

    _invoice(db, world)
    _part_pay(db, world)
    path = tmp_path / "gaps.csv"
    result = export_shortfalls(db, path=path, as_of="2026-06-30")
    assert result["rows"] == 1
    assert result["gap"] == "20.00"
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["customer"] == world.customer
    assert rows[0]["last_payment_on"] == "2026-02-10"
    assert rows[0]["days_since_payment"] == "140"


def test_the_csv_takes_the_same_window_as_the_report(db: Database, world: World, tmp_path) -> None:
    """The file is the report, not a second opinion about it."""
    import csv

    from demurly.domain.csv_export_credit import export_shortfalls

    _invoice(db, world)
    _part_pay(db, world, on="2026-06-25")
    path = tmp_path / "recent.csv"
    assert export_shortfalls(db, path=path, as_of="2026-06-30", min_days=30)["rows"] == 0
    with path.open(encoding="utf-8", newline="") as handle:
        assert list(csv.DictReader(handle)) == []


def test_the_export_runs_from_the_parser(db: Database, world: World, tmp_path, capsys) -> None:
    """`export shortfalls` writes the file and says what the gap came to."""
    from demurly.cli.main import main

    _invoice(db, world)
    _part_pay(db, world)
    target = tmp_path / "gaps.csv"
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db.path),
                "export",
                "shortfalls",
                "--as-of",
                "2026-06-30",
                "--file",
                str(target),
            ]
        )
        == 0
    )
    assert "rows\t1" in capsys.readouterr().out
    assert target.exists()


def test_the_gaps_roll_up_by_segment(db: Database, world: World) -> None:
    """A trade that part-pays and stops is a different problem from one that never pays."""
    from demurly.domain.registry import update_customer_terms

    _invoice(db, world)
    _part_pay(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    rows = shortfalls(db, as_of="2026-06-30")["by_segment"]
    assert rows[0]["segment"] == "NVOCC"
    assert rows[0]["gap"] == "20.00"
    assert rows[0]["uncovered"] == "20.00"


def test_an_account_with_no_segment_gaps_into_unassigned(db: Database, world: World) -> None:
    """The rollup must add up to the book."""
    _invoice(db, world)
    _part_pay(db, world)
    rows = shortfalls(db, as_of="2026-06-30")["by_segment"]
    assert [row["segment"] for row in rows] == ["unassigned"]


def test_the_segment_gaps_can_be_written_as_csv(db: Database, world: World, tmp_path) -> None:
    """The meeting reads the trade; the invoices belong to whoever is chasing."""
    import csv

    from demurly.domain.csv_export_credit import export_shortfalls
    from demurly.domain.registry import update_customer_terms

    _invoice(db, world)
    _part_pay(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    path = tmp_path / "gaps.csv"
    result = export_shortfalls(db, path=path, as_of="2026-06-30", by_segment=True)
    assert result["rows"] == 1
    assert result["by_segment"] is True
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["segment"] == "NVOCC"
    assert rows[0]["gap"] == "20.00"


def test_the_segment_view_runs_from_the_parser(
    db: Database, world: World, tmp_path, capsys
) -> None:
    """`report shortfalls --by-segment` prints the segment column."""
    from demurly.cli.main import main
    from demurly.domain.registry import update_customer_terms

    _invoice(db, world)
    _part_pay(db, world)
    update_customer_terms(db, actor="setup", code=world.customer, segment="nvocc")
    capsys.readouterr()
    assert (
        main(
            ["--db", str(db.path), "report", "shortfalls", "--as-of", "2026-06-30", "--by-segment"]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "NVOCC" in out
    assert out.splitlines()[0].startswith("segment")
    target = tmp_path / "gaps.csv"
    assert (
        main(
            [
                "--db",
                str(db.path),
                "export",
                "shortfalls",
                "--as-of",
                "2026-06-30",
                "--by-segment",
                "--file",
                str(target),
            ]
        )
        == 0
    )
