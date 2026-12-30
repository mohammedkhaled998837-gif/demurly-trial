"""Remaining refusal branches: logging, tariffs in doctor, invoices and imports."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from conftest import World, ship
from demurly.cli.logging_setup import configure
from demurly.domain.admin import diagnose
from demurly.domain.csv_io import import_moves
from demurly.domain.disputes import decide_dispute, open_dispute
from demurly.domain.identifiers import normalise_code, normalise_equipment_code
from demurly.domain.importexport import export_backup, restore_backup
from demurly.domain.invoices import create_invoice, preview_invoice, void_invoice
from demurly.domain.payments import record_payment
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind, DisputeStatus, PaymentMethod
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import periods
from demurly.store.db import Database


def test_logging_refuses_an_unknown_level() -> None:
    with pytest.raises(ValueError, match="unknown log level"):
        configure("verbose")


def test_doctor_flags_a_corrupt_tariff_table(db: Database, world: World) -> None:
    db.connection.execute("UPDATE tariffs SET tiers_json = 'not json'")
    report = diagnose(db)
    broken = [check["check"] for check in report["checks"] if not check["ok"]]
    assert "tariff tiers" in broken


def test_identifier_bounds() -> None:
    with pytest.raises(DemurlyError) as caught:
        normalise_code("", field="code")
    assert caught.value.code is ErrorCode.MISSING_FIELD
    with pytest.raises(DemurlyError) as caught:
        normalise_equipment_code("", field="code")
    assert caught.value.code is ErrorCode.MISSING_FIELD
    with pytest.raises(DemurlyError) as caught:
        normalise_equipment_code("TOO-LONG-CODE", field="code")
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_deciding_a_dispute_with_a_bad_decision_is_refused(db: Database, world: World) -> None:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    dispute = open_dispute(
        db, actor="desk", period_id=int(period["id"]), opened_on="2026-01-21", reason="claim"
    )
    with pytest.raises(DemurlyError) as caught:
        decide_dispute(
            db,
            actor="supervisor",
            dispute_id=int(dispute["id"]),
            decision=DisputeStatus.OPEN,
            decided_on="2026-01-22",
        )
    assert caught.value.code is ErrorCode.DISPUTE_STATE


def test_an_explicit_invoice_number_is_used(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24", number="MANUAL-1"
    )
    assert invoice.invoice["number"] == "MANUAL-1"


def test_voiding_an_already_void_invoice_is_refused(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    void_invoice(db, actor="billing", number=invoice.invoice["number"], reason="wrong")
    with pytest.raises(DemurlyError) as caught:
        void_invoice(db, actor="billing", number=invoice.invoice["number"], reason="again")
    assert caught.value.code is ErrorCode.INVOICE_STATE


def test_targeting_an_invoice_with_nothing_due_is_refused(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    invoice = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    )
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        amount="30.00",
        method=PaymentMethod.CASH,
        reference="R-1",
    )
    with pytest.raises(DemurlyError) as caught:
        record_payment(
            db,
            actor="cashier",
            customer_code=world.customer,
            received_on="2026-02-02",
            amount="1.00",
            method=PaymentMethod.CASH,
            reference="R-2",
            invoice_number=invoice.invoice["number"],
        )
    assert caught.value.code in {ErrorCode.INVOICE_OVERPAID, ErrorCode.INVOICE_STATE}


def test_preview_rejects_a_period_that_is_not_open(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    with pytest.raises(DemurlyError) as caught:
        preview_invoice(db, customer_code=world.customer, issued_on="2026-01-25")
    assert caught.value.code is ErrorCode.NOTHING_TO_INVOICE


def test_import_refuses_an_empty_file(db: Database, tmp_path: Path) -> None:
    path = tmp_path / "empty.csv"
    path.write_text("", encoding="utf-8")
    with pytest.raises(DemurlyError) as caught:
        import_moves(db, actor="desk", path=path)
    assert caught.value.code is ErrorCode.UNPARSEABLE_ROW


def test_restore_refuses_an_unknown_format(db: Database, tmp_path: Path) -> None:
    archive = tmp_path / "odd.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("ledger.db", b"")
        handle.writestr("manifest.json", json.dumps({"format": "other", "schema_version": 1}))
    with pytest.raises(DemurlyError) as caught:
        restore_backup(backup_path=archive, target_path=tmp_path / "restored.db")
    assert caught.value.code is ErrorCode.BACKUP_INTEGRITY


def test_restore_refuses_a_missing_backup(tmp_path: Path) -> None:
    with pytest.raises(DemurlyError) as caught:
        restore_backup(backup_path=tmp_path / "absent.zip", target_path=tmp_path / "x.db")
    assert caught.value.code is ErrorCode.NOT_FOUND


def test_backup_then_restore_keeps_the_rows(db: Database, world: World, tmp_path: Path) -> None:
    ship(db, world)
    archive = tmp_path / "backup.zip"
    export_backup(db, path=archive)
    target = tmp_path / "restored.db"
    result = restore_backup(backup_path=archive, target_path=target)
    assert result["counts"]["containers"] == 1
    restored = Database.open(target)
    try:
        assert restored.connection.execute("SELECT count(*) AS n FROM moves").fetchone()["n"] == 3
    finally:
        restored.close()


def test_period_list_filters_by_start_window(db: Database, world: World) -> None:

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    inside = periods.list_periods(db.connection, start_from="2026-01-01", start_to="2026-01-31")
    outside = periods.list_periods(db.connection, start_from="2026-02-01")
    assert len(inside) == 1
    assert outside == []
