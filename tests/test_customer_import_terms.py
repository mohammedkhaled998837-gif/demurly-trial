"""Onboarding customers with the terms they actually signed."""

from __future__ import annotations

from pathlib import Path

from demurly.domain.csv_io import import_customers
from demurly.store import organisation
from demurly.store.db import Database

HEADER = (
    "code,name,billing_email,payment_terms_days,discount_bp,credit_limit,"
    "vat_rate,vat_number,interest_rate,interest_grace_days,claim_window_days\n"
)


def _write(tmp_path: Path, rows: list[str]) -> Path:
    path = tmp_path / "customers.csv"
    path.write_text(HEADER + "".join(rows), encoding="utf-8")
    return path


def test_the_import_carries_every_term_a_contract_has(db: Database, tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        [
            "ACME,Acme Shipping,ap@acme.example,45,500,10000.00,14,eg 123 456 789,18,10,60\n",
        ],
    )
    report = import_customers(db, actor="credit", path=path)
    assert report.ok
    customer = organisation.get_customer(db.connection, "ACME")
    assert customer["payment_terms_days"] == 45
    assert customer["discount_bp"] == 500
    assert customer["vat_bp"] == 1400
    assert customer["vat_number"] == "EG123456789"
    assert customer["interest_bp"] == 1800
    assert customer["interest_grace_days"] == 10
    assert customer["claim_window_days"] == 60


def test_an_empty_column_leaves_the_default(db: Database, tmp_path: Path) -> None:
    path = _write(tmp_path, ["NILE,Nile Logistics,,,,,,,,\n"])
    report = import_customers(db, actor="credit", path=path)
    assert report.ok
    customer = organisation.get_customer(db.connection, "NILE")
    assert customer["vat_bp"] == 0
    assert customer["interest_bp"] == 0
    assert customer["interest_grace_days"] == 0
    assert customer["claim_window_days"] == 0


def test_a_bad_rate_is_refused_by_line(db: Database, tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        [
            "BAD,Bad Co,,,,,fourteen,,,, \n",
            "GOOD,Good Co,,,,,14,,,,\n",
        ],
    )
    report = import_customers(db, actor="credit", path=path)
    assert not report.ok
    assert report.rejected[0]["line"] == 2
    assert report.accepted == 1
    assert organisation.get_customer(db.connection, "GOOD")["vat_bp"] == 1400
