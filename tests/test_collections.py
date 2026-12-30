"""Billed against collected, month by month: the figure a revenue report hides."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain.collections import collections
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


def test_a_month_says_what_was_billed_and_what_arrived(db: Database, world: World) -> None:
    """A good month and a slow month look the same in a revenue report."""
    invoice = _bill(db, world)
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-05",
        amount="10.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TRX-1",
        invoice_number=invoice["number"],
    )
    payload = collections(db, as_of="2026-02-20", months=2)
    january = next(row for row in payload["rows"] if row["month"] == "2026-01")
    february = next(row for row in payload["rows"] if row["month"] == "2026-02")
    assert january["billed"] == "30.00"
    assert january["collected"] == "0.00"
    assert january["collection_pct"] == 0.0
    assert february["collected"] == "10.00"
    assert february["billed"] == "0.00"
    assert february["collection_pct"] is None


def test_the_months_are_listed_oldest_first(db: Database, world: World) -> None:
    """A series is read left to right."""
    _bill(db, world)
    payload = collections(db, as_of="2026-03-15", months=3)
    assert [row["month"] for row in payload["rows"]] == ["2026-01", "2026-02", "2026-03"]
    assert payload["rows"][-1]["window"] == ["2026-03-01", "2026-03-31"]


def test_a_reversed_receipt_does_not_count_as_collected(db: Database, world: World) -> None:
    """Money that bounced is not money collected."""
    from demurly.domain.payments import reverse_payment

    invoice = _bill(db, world)
    payment = record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-01-28",
        amount="10.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TRX-2",
        invoice_number=invoice["number"],
    )
    reverse_payment(
        db,
        actor="supervisor",
        payment_id=int(payment["payment"]["id"]),
        reversed_on="2026-01-30",
        reason="the transfer bounced",
    )
    payload = collections(db, as_of="2026-02-20", months=2)
    january = next(row for row in payload["rows"] if row["month"] == "2026-01")
    assert january["collected"] == "0.00"


def test_a_window_of_no_months_is_refused(db: Database, world: World) -> None:
    """A series with no months measures nothing."""
    ship(db, world)
    with pytest.raises(DemurlyError) as caught:
        collections(db, as_of="2026-02-20", months=0)
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_the_report_can_answer_for_one_customer(db: Database, world: World) -> None:
    """A controller asking about one account should not read the whole book."""
    _bill(db, world)
    mine = collections(db, as_of="2026-02-20", months=2, customer_code=world.customer.lower())
    assert mine["customer"] == world.customer
    assert mine["billed"] == "30.00"
    nobody = collections(db, as_of="2026-02-20", months=2, customer_code="NOBODY")
    assert nobody["billed"] == "0.00"
    assert nobody["collection_pct"] is None


def test_promises_are_counted_in_the_month_they_were_made(db: Database, world: World) -> None:
    """A shortfall someone has a plan for is a different problem."""
    from demurly.domain.promises import promise_payment

    invoice = _bill(db, world)
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        promised_on="2026-02-10",
        amount="30.00",
    )
    from demurly.domain.promises import keep_promise

    keep_promise(db, actor="cashier", promise_id=int(promise["id"]), kept_on="2026-02-09")
    payload = collections(db, as_of="2026-02-20", months=2)
    february = next(row for row in payload["rows"] if row["month"] == "2026-02")
    assert february["promised"] == "30.00"
    assert february["promises_kept"] == 1
    assert february["promises_broken"] == 0


def test_the_table_can_be_written_as_csv(db: Database, world: World, tmp_path) -> None:
    """The board pack needs the series in a file."""
    import csv

    from demurly.domain.csv_export import export_collections

    _bill(db, world)
    path = tmp_path / "collections.csv"
    result = export_collections(db, path=path, as_of="2026-02-20", months=2)
    assert result["rows"] == 2
    assert result["collection_pct"] == 0.0
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["month"] == "2026-01"
    assert rows[0]["billed"] == "30.00"
    assert rows[0]["collection_pct"] == "0.0"


def test_the_report_and_the_export_run_from_the_parser(tmp_path, capsys) -> None:
    """Both commands answer through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    out = tmp_path / "collections.csv"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "collections", "--months", "2"]) == 0
    assert "collection_pct\tNone" in capsys.readouterr().out
    assert (
        main(
            [
                "--db",
                str(db),
                "export",
                "collections",
                "--as-of",
                "2026-02-20",
                "--months",
                "2",
                "--file",
                str(out),
            ]
        )
        == 0
    )
    assert out.exists()
    assert "rows\t2" in capsys.readouterr().out


def test_the_report_groups_the_window_by_customer(db: Database, world: World) -> None:
    """A manager asks which account is not paying, not which month was quiet."""
    _bill(db, world)
    payload = collections(db, as_of="2026-02-20", months=2)
    assert [row["customer"] for row in payload["by_customer"]] == [world.customer]
    assert payload["by_customer"][0]["billed"] == "30.00"
    assert payload["by_customer"][0]["collection_pct"] == 0.0
