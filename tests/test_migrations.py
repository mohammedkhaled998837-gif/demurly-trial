"""Schema evolution: contiguity, name matching, failure wrapping and upgrades."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.specs.schema import MIGRATIONS, SCHEMA_VERSION
from demurly.store.db import Database


def test_a_new_ledger_carries_every_migration(tmp_path: Path) -> None:
    database = Database.create(tmp_path / "ledger.db")
    try:
        assert database.schema_version == SCHEMA_VERSION
        versions = [
            row["version"]
            for row in database.connection.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            ).fetchall()
        ]
        assert versions == [migration.version for migration in MIGRATIONS]
        tables = {
            row["name"]
            for row in database.connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert "booking_free_days" in tables
        assert "instalment_plans" in tables
        assert "instalments" in tables
    finally:
        database.close()


def test_creating_over_an_existing_file_is_refused(tmp_path: Path) -> None:
    target = tmp_path / "ledger.db"
    target.write_text("not a ledger", encoding="utf-8")
    with pytest.raises(DemurlyError) as caught:
        Database.create(target)
    assert caught.value.code is ErrorCode.DATABASE_EXISTS


def test_opening_a_file_that_is_not_a_database_is_refused(tmp_path: Path) -> None:
    target = tmp_path / "notes.db"
    target.write_text("plain text", encoding="utf-8")
    with pytest.raises(DemurlyError) as caught:
        Database.open(target)
    assert caught.value.code in {ErrorCode.DATABASE_MISSING, ErrorCode.MIGRATION_CONFLICT}


def test_opening_a_missing_ledger_is_refused(tmp_path: Path) -> None:
    with pytest.raises(DemurlyError) as caught:
        Database.open(tmp_path / "absent.db")
    assert caught.value.code is ErrorCode.DATABASE_MISSING


def test_a_gap_in_the_recorded_migrations_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "ledger.db"
    database = Database.create(path)
    database.connection.execute("DELETE FROM schema_migrations WHERE version = 1")
    database.close()
    with pytest.raises(DemurlyError) as caught:
        Database.open(path)
    assert caught.value.code is ErrorCode.MIGRATION_CONFLICT


def test_a_renamed_migration_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "ledger.db"
    database = Database.create(path)
    database.connection.execute("UPDATE schema_migrations SET name = 'renamed' WHERE version = 1")
    database.close()
    with pytest.raises(DemurlyError) as caught:
        Database.open(path)
    assert caught.value.code is ErrorCode.MIGRATION_CONFLICT


def test_a_failed_migration_is_wrapped_and_rolled_back(tmp_path: Path) -> None:
    path = tmp_path / "ledger.db"
    database = Database.create(path)
    database.connection.execute("DROP TABLE booking_free_days")
    database.connection.execute("DELETE FROM schema_migrations WHERE version = 2")
    database.connection.execute("CREATE TABLE booking_free_days (blocked INTEGER)")
    database.close()
    with pytest.raises(DemurlyError) as caught:
        Database.open(path)
    assert caught.value.code is ErrorCode.MIGRATION_CONFLICT
    connection = sqlite3.connect(str(path))
    try:
        applied = connection.execute("SELECT count(*) FROM schema_migrations").fetchone()[0]
    finally:
        connection.close()
    assert applied == SCHEMA_VERSION - 1


def test_a_ledger_from_an_older_release_upgrades_and_stays_healthy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A desk that skipped a few releases opens its ledger and finds it whole."""
    from demurly.domain.admin import healthcheck
    from demurly.store import db as db_module

    path = tmp_path / "old.db"
    prefix = MIGRATIONS[:15]
    monkeypatch.setattr(db_module, "MIGRATIONS", prefix)
    monkeypatch.setattr(db_module, "SCHEMA_VERSION", prefix[-1].version)
    old = Database.create(path)
    assert old.schema_version == 15
    old.connection.execute(
        """
        INSERT INTO customers (code, name, billing_email, payment_terms_days, discount_bp,
                              credit_limit_cents, claim_window_days, active, created_at)
        VALUES ('OLD', 'Old Customer', '', 30, 0, 0, 0, 1, '2026-01-01T00:00:00+00:00')
        """
    )
    old.connection.execute(
        """
        INSERT INTO invoices (number, customer_id, issued_on, due_on, subtotal_cents,
                              discount_cents, vat_cents, total_cents, status, kind, created_at)
        VALUES ('INV-OLD', (SELECT id FROM customers WHERE code = 'OLD'), '2026-01-01',
                '2026-01-31', 1000, 0, 0, 1000, 'issued', 'interest',
                '2026-01-01T00:00:00+00:00')
        """
    )
    old.close()

    monkeypatch.undo()
    upgraded = Database.open(path)
    try:
        assert upgraded.schema_version == SCHEMA_VERSION
        columns = {
            row["name"]
            for row in upgraded.connection.execute("PRAGMA table_info(credit_notes)").fetchall()
        }
        assert {"reversed_on", "reversal_reason"} <= columns
        line_columns = {
            row["name"]
            for row in upgraded.connection.execute("PRAGMA table_info(invoice_lines)").fetchall()
        }
        assert "source_invoice_id" in line_columns
        assert healthcheck(upgraded)["status"] == "ok"
    finally:
        upgraded.close()
