"""A bank export imported as receipts: good rows land, bad rows are named."""

from __future__ import annotations

from pathlib import Path

import pytest

from conftest import World, ship
from demurly.domain.bank_import import import_payments
from demurly.domain.invoices import create_invoice, invoice_view
from demurly.domain.money import format_cents
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database

HEADER = "customer,received_on,amount,method,reference,invoice\n"


def _two_invoices(db: Database, world: World) -> list[dict]:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    first = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-24"
    ).invoice
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DETENTION,
    )
    second = create_invoice(
        db, actor="billing", customer_code=world.customer, issued_on="2026-01-25"
    ).invoice
    return [first, second]


def _write(tmp_path: Path, rows: list[str]) -> Path:
    path = tmp_path / "bank.csv"
    path.write_text(HEADER + "".join(rows), encoding="utf-8")
    return path


def test_every_row_becomes_a_receipt(db: Database, world: World, tmp_path: Path) -> None:
    first, second = _two_invoices(db, world)
    path = _write(
        tmp_path,
        [
            f"{world.customer},2026-02-01,{format_cents(first['total_cents'])},"
            f"bank_transfer,TRX-1,{first['number']}\n",
            f"{world.customer},2026-02-02,{format_cents(second['total_cents'])},"
            f"card,TRX-2,{second['number']}\n",
        ],
    )
    report = import_payments(db, actor="cashier", path=path)
    assert report.ok
    assert report.accepted == 2
    assert invoice_view(db, first["number"])["outstanding_cents"] == 0
    assert invoice_view(db, second["number"])["outstanding_cents"] == 0


def test_a_refused_row_is_named_and_the_rest_still_land(
    db: Database, world: World, tmp_path: Path
) -> None:
    first, _ = _two_invoices(db, world)
    path = _write(
        tmp_path,
        [
            f"{world.customer},2026-02-01,10.00,bank_transfer,TRX-1,INV-2026-99999\n",
            f"{world.customer},2026-02-02,1.00,bank_transfer,TRX-2,{first['number']}\n",
        ],
    )
    report = import_payments(db, actor="cashier", path=path)
    assert not report.ok
    assert report.accepted == 1
    assert report.rejected[0]["line"] == 2
    assert report.rejected[0]["code"] == ErrorCode.NOT_FOUND.code
    assert invoice_view(db, first["number"])["outstanding_cents"] == int(first["total_cents"]) - 100


def test_an_overpayment_is_refused_rather_than_held(
    db: Database, world: World, tmp_path: Path
) -> None:
    first, _ = _two_invoices(db, world)
    path = _write(
        tmp_path, [f"{world.customer},2026-02-01,500.00,bank_transfer,TRX-1,{first['number']}\n"]
    )
    report = import_payments(db, actor="cashier", path=path)
    assert report.rejected[0]["code"] == ErrorCode.INVOICE_OVERPAID.code


def test_an_unknown_method_is_refused(db: Database, world: World, tmp_path: Path) -> None:
    first, _ = _two_invoices(db, world)
    path = _write(
        tmp_path, [f"{world.customer},2026-02-01,10.00,carrier_pigeon,TRX-1,{first['number']}\n"]
    )
    report = import_payments(db, actor="cashier", path=path)
    assert report.rejected[0]["code"] == ErrorCode.UNKNOWN_TOKEN.code


def test_a_column_the_import_does_not_know_is_refused(
    db: Database, world: World, tmp_path: Path
) -> None:
    path = tmp_path / "bank.csv"
    path.write_text("customer,received_on,amount,method,reference,currency\n", encoding="utf-8")
    with pytest.raises(DemurlyError) as caught:
        import_payments(db, actor="cashier", path=path)
    assert caught.value.code is ErrorCode.UNKNOWN_COLUMN


def test_a_missing_file_is_refused(db: Database, world: World, tmp_path: Path) -> None:
    with pytest.raises(DemurlyError) as caught:
        import_payments(db, actor="cashier", path=tmp_path / "nothing.csv")
    assert caught.value.code is ErrorCode.NOT_FOUND


def test_importing_the_same_file_twice_is_refused_row_by_row(
    db: Database, world: World, tmp_path: Path
) -> None:
    first, _ = _two_invoices(db, world)
    path = _write(
        tmp_path,
        [f"{world.customer},2026-02-01,10.00,bank_transfer,TRX-1,{first['number']}\n"],
    )
    assert import_payments(db, actor="cashier", path=path).ok
    again = import_payments(db, actor="cashier", path=path)
    assert not again.ok
    assert again.accepted == 0
    assert again.rejected[0]["code"] == ErrorCode.DUPLICATE.code
    assert (
        invoice_view(db, first["number"])["outstanding_cents"] == int(first["total_cents"]) - 1000
    )


def test_a_row_without_a_bank_reference_is_refused(
    db: Database, world: World, tmp_path: Path
) -> None:
    first, _ = _two_invoices(db, world)
    path = _write(
        tmp_path, [f"{world.customer},2026-02-01,10.00,bank_transfer,,{first['number']}\n"]
    )
    report = import_payments(db, actor="cashier", path=path)
    assert report.rejected[0]["code"] == ErrorCode.MISSING_FIELD.code


def test_two_rows_with_the_same_reference_in_one_file_land_once(
    db: Database, world: World, tmp_path: Path
) -> None:
    """A statement that repeats a line is a bank's mistake, not two payments."""
    _two_invoices(db, world)
    path = tmp_path / "bank.csv"
    path.write_text(
        HEADER
        + f"{world.customer},2026-02-01,10.00,bank_transfer,REF-DUP,\n"
        + f"{world.customer},2026-02-01,10.00,bank_transfer,REF-DUP,\n",
        encoding="utf-8",
    )
    report = import_payments(db, actor="cashier", path=path)
    assert report.accepted == 1
    assert len(report.rejected) == 1
    assert "REF-DUP" in report.rejected[0]["detail"]
