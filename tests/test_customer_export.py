"""The customer book leaves and comes back in the same shape."""

from __future__ import annotations

from pathlib import Path

from conftest import World
from demurly.domain.csv_io import import_customers
from demurly.domain.register_export import export_customers
from demurly.domain.registry import update_customer_terms
from demurly.store import organisation
from demurly.store.db import Database


def test_the_book_round_trips_through_the_import(
    db: Database, world: World, tmp_path: Path
) -> None:
    update_customer_terms(
        db,
        actor="credit",
        code=world.customer,
        vat_bp=1400,
        vat_number="EG123456789",
        interest_bp=1800,
        interest_grace_days=10,
        claim_window_days=60,
        payment_terms_days=45,
        discount_bp=250,
    )
    path = tmp_path / "customers.csv"
    result = export_customers(db, path=path)
    assert result["rows"] == 1
    header = path.read_text(encoding="utf-8").splitlines()[0]
    assert header.startswith("code,name,billing_email")

    organisation.create_customer(db.connection, code="OTHER", name="Other Co")
    second = tmp_path / "customers-again.csv"
    exported = export_customers(db, path=second)
    assert exported["rows"] == 2
    imported = import_customers(db, actor="credit", path=second)
    assert not imported.ok
    assert {item["code"] for item in imported.rejected} == {"DEMU-1004"}


def test_the_exported_rates_read_as_percentages(db: Database, world: World, tmp_path: Path) -> None:
    import csv as csv_module

    update_customer_terms(db, actor="credit", code=world.customer, vat_bp=1450, interest_bp=1850)
    path = tmp_path / "customers.csv"
    export_customers(db, path=path)
    with path.open(newline="", encoding="utf-8") as handle:
        row = next(iter(csv_module.DictReader(handle)))
    assert row["vat_rate"] == "14.5"
    assert row["interest_rate"] == "18.5"


def test_the_export_refuses_to_replace_a_file(db: Database, world: World, tmp_path: Path) -> None:
    import pytest

    from demurly.specs.errors import DemurlyError, ErrorCode

    path = tmp_path / "customers.csv"
    export_customers(db, path=path)
    with pytest.raises(DemurlyError) as caught:
        export_customers(db, path=path)
    assert caught.value.code is ErrorCode.DATABASE_EXISTS
