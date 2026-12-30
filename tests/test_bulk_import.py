"""Onboarding a desk: customers and a fleet from a spreadsheet export."""

from __future__ import annotations

import os
from pathlib import Path

from conftest import World, ship
from demurly.domain.csv_io import import_containers, import_customers
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import organisation
from demurly.store.db import Database


def test_customers_are_imported_with_their_terms(db: Database, tmp_path: Path) -> None:
    path = tmp_path / "customers.csv"
    path.write_text(
        "code,name,billing_email,payment_terms_days,discount_bp,credit_limit\n"
        "ACME,Acme Trading,ap@acme.example,45,250,10000.00\n"
        "BETA,Beta Shipping,,30,,500.00\n",
        encoding="utf-8",
    )
    report = import_customers(db, actor="setup", path=path)
    assert report.accepted == 2
    assert report.rejected == []
    acme = organisation.get_customer(db.connection, "ACME")
    assert acme["payment_terms_days"] == 45
    assert acme["discount_bp"] == 250
    assert acme["credit_limit_cents"] == 1000000
    beta = organisation.get_customer(db.connection, "BETA")
    assert beta["payment_terms_days"] == 30
    assert beta["billing_email"] is None


def test_a_bad_customer_row_comes_back_with_its_line(db: Database, tmp_path: Path) -> None:
    path = tmp_path / "customers.csv"
    path.write_text(
        "code,name,billing_email,payment_terms_days,discount_bp,credit_limit\n"
        "ACME,Acme Trading,,30,,0.00\n"
        "ACME,Duplicate,,30,,0.00\n"
        ",,,\n",
        encoding="utf-8",
    )
    report = import_customers(db, actor="setup", path=path)
    assert report.accepted == 1
    assert [item["line"] for item in report.rejected] == [3, 4]
    assert report.rejected[0]["code"] == ErrorCode.DUPLICATE.code


def test_a_fractional_credit_limit_is_refused_on_its_line(db: Database, tmp_path: Path) -> None:
    path = tmp_path / "customers.csv"
    path.write_text(
        "code,name,billing_email,payment_terms_days,discount_bp,credit_limit\n"
        "ACME,Acme Trading,,30,,10.005\n",
        encoding="utf-8",
    )
    report = import_customers(db, actor="setup", path=path)
    assert report.accepted == 0
    assert report.rejected[0]["code"] == ErrorCode.FRACTIONAL_CENTS.code


def test_a_fleet_is_imported_and_a_bad_number_is_refused(
    db: Database, world: World, tmp_path: Path
) -> None:
    path = tmp_path / "containers.csv"
    path.write_text(
        "number,type,carrier,owner\n"
        f"MSKU1234565,{world.type_code},{world.carrier},\n"
        f"CSQU3054384,{world.type_code},{world.carrier},\n",
        encoding="utf-8",
    )
    report = import_containers(db, actor="setup", path=path)
    assert report.accepted == 1
    assert report.rejected[0]["line"] == 3
    assert report.rejected[0]["code"] == ErrorCode.INVALID_CONTAINER_NUMBER.code
    assert organisation is not None


def test_an_import_with_an_unknown_column_is_refused_before_any_row(
    db: Database, tmp_path: Path
) -> None:
    import pytest

    path = tmp_path / "customers.csv"
    path.write_text("code,name,colour\nACME,Acme,red\n", encoding="utf-8")
    with pytest.raises(DemurlyError) as caught:
        import_customers(db, actor="setup", path=path)
    assert caught.value.code is ErrorCode.UNKNOWN_COLUMN


def test_the_invoice_register_carries_every_settlement_column(
    db: Database, world: World, tmp_path: Path
) -> None:
    import csv as csv_module

    from demurly.domain.csv_export import export_invoices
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
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    path = tmp_path / "invoices.csv"
    result = export_invoices(db, path=path)
    assert result["rows"] == 1
    with path.open(newline="", encoding="utf-8") as handle:
        row = next(iter(csv_module.DictReader(handle)))
    assert row["total"] == "30.00"
    assert row["outstanding"] == "30.00"
    assert row["paid"] == "0.00"
    assert row["credited"] == "0.00"
    assert row["written_off"] == "0.00"
    assert row["status"] == "issued"
    if os.name != "nt":  # Windows has no owner-only mode bits
        assert path.stat().st_mode & 0o777 == 0o600
