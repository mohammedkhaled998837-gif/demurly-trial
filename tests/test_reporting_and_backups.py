"""Coverage for the reporting layer, identifiers and the backup failure paths."""

from __future__ import annotations

import json
import os
import zipfile
from pathlib import Path

import pytest

from conftest import World, ship
from demurly.domain import receivables, reporting
from demurly.domain.identifiers import (
    normalise_code,
    normalise_equipment_code,
    normalise_reference,
    optional_text,
    require_text,
)
from demurly.domain.importexport import export_backup, restore_backup
from demurly.domain.invoices import create_invoice
from demurly.domain.payments import record_payment
from demurly.domain.period_admin import compute_period
from demurly.domain.statement import statement as customer_statement
from demurly.specs.enums import ChargeKind, DayBasis, PaymentMethod
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def bill_one_cycle(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )


def test_reporting_covers_every_section(db: Database, world: World) -> None:
    bill_one_cycle(db, world)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    operations = reporting.operations(db, as_of="2026-01-25")
    assert operations["containers"]
    assert operations["clocks"][0]["charge_kind"] == "demurrage"
    assert operations["exposure"][0]["carrier"] == world.carrier
    ageing = receivables.ageing(db, as_of="2026-02-25")
    assert ageing["customers"][0]["customer_code"] == world.customer
    assert reporting.revenue(db)["months"][0]["month"] == "2026-01"
    assert receivables.unbilled(db)["customers"][0]["invoiced"] == "30.00"
    assert reporting.disputes(db)["statuses"] == []


def test_statement_lists_open_invoices(db: Database, world: World) -> None:
    bill_one_cycle(db, world)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    statement = customer_statement(db, customer_code=world.customer, as_of="2026-02-25")
    assert statement["invoices"][0]["days_late"] == 2
    assert statement["outstanding_cents"] == 3000


def test_statement_after_payment_shows_nothing_open(db: Database, world: World) -> None:
    bill_one_cycle(db, world)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        amount="30.00",
        method=PaymentMethod.CARD,
        reference="TRX-1",
    )
    statement = customer_statement(db, customer_code=world.customer, as_of="2026-02-25")
    assert statement["invoices"] == []
    assert statement["outstanding_cents"] == 0


def test_ageing_buckets_split_by_days_late(db: Database, world: World) -> None:
    bill_one_cycle(db, world)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    buckets = receivables.ageing(db, as_of="2026-05-30")["customers"][0]
    assert buckets["90+"] == "30.00"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("egaly", "EGALY"), ("port-said", "PORT-SAID"), ("a1", "A1")],
)
def test_codes_normalise(raw: str, expected: str) -> None:
    assert normalise_code(raw, field="code") == expected


@pytest.mark.parametrize("raw", ["", "1ABC", "A B", "A" * 40])
def test_codes_refuse_bad_input(raw: str) -> None:
    with pytest.raises(DemurlyError):
        normalise_code(raw, field="code")


def test_equipment_codes_may_start_with_a_digit() -> None:
    assert normalise_equipment_code("40hc", field="code") == "40HC"
    with pytest.raises(DemurlyError) as caught:
        normalise_equipment_code("40 HC!", field="code")
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_reference_and_text_helpers() -> None:
    assert normalise_reference(" BL-1001 ", field="bl") == "BL-1001"
    assert optional_text("  ", field="note") is None
    assert optional_text(None, field="note") is None
    assert require_text(" Acme ", field="name") == "Acme"
    with pytest.raises(DemurlyError) as caught:
        require_text("x" * 500, field="name")
    assert caught.value.code is ErrorCode.INVALID_VALUE


def test_backup_refuses_an_existing_target(db: Database, world: World, tmp_path: Path) -> None:
    target = tmp_path / "backup.zip"
    target.write_bytes(b"not a backup")
    with pytest.raises(DemurlyError) as caught:
        export_backup(db, path=target)
    assert caught.value.code is ErrorCode.DATABASE_EXISTS


def test_restore_refuses_a_missing_manifest(db: Database, world: World, tmp_path: Path) -> None:
    archive = tmp_path / "broken.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("ledger.db", b"")
    with pytest.raises(DemurlyError) as caught:
        restore_backup(backup_path=archive, target_path=tmp_path / "restored.db")
    assert caught.value.code is ErrorCode.BACKUP_INTEGRITY


def test_restore_refuses_a_checksum_mismatch(db: Database, world: World, tmp_path: Path) -> None:
    archive = tmp_path / "good.zip"
    export_backup(db, path=archive)
    tampered = tmp_path / "tampered.zip"
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(tampered, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "ledger.db":
                data = data + b"tampered"
            target.writestr(name, data)
    with pytest.raises(DemurlyError) as caught:
        restore_backup(backup_path=tampered, target_path=tmp_path / "restored.db")
    assert caught.value.code is ErrorCode.BACKUP_INTEGRITY


def test_restore_refuses_a_newer_schema(db: Database, world: World, tmp_path: Path) -> None:
    archive = tmp_path / "future.zip"
    export_backup(db, path=archive)
    future = tmp_path / "future-schema.zip"
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(future, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "manifest.json":
                manifest = json.loads(data)
                manifest["schema_version"] = 99
                data = json.dumps(manifest).encode()
            target.writestr(name, data)
    with pytest.raises(DemurlyError) as caught:
        restore_backup(backup_path=future, target_path=tmp_path / "restored.db")
    assert caught.value.code is ErrorCode.BACKUP_INTEGRITY


def test_restore_refuses_an_existing_target(db: Database, world: World, tmp_path: Path) -> None:
    archive = tmp_path / "good.zip"
    export_backup(db, path=archive)
    existing = tmp_path / "already.db"
    existing.write_bytes(b"")
    with pytest.raises(DemurlyError) as caught:
        restore_backup(backup_path=archive, target_path=existing)
    assert caught.value.code is ErrorCode.DATABASE_EXISTS


def test_import_refuses_unknown_columns(db: Database, world: World, tmp_path: Path) -> None:
    from demurly.domain.csv_io import import_moves

    path = tmp_path / "bad.csv"
    path.write_text("container,booking,kind,location,occurred_on,mystery\n", encoding="utf-8")
    with pytest.raises(DemurlyError) as caught:
        import_moves(db, actor="desk", path=path)
    assert caught.value.code is ErrorCode.UNKNOWN_COLUMN


def test_import_refuses_a_missing_file(db: Database, tmp_path: Path) -> None:
    from demurly.domain.csv_io import import_moves

    with pytest.raises(DemurlyError) as caught:
        import_moves(db, actor="desk", path=tmp_path / "absent.csv")
    assert caught.value.code is ErrorCode.NOT_FOUND


def test_utilisation_reports_teu_days_and_free_time(db: Database, world: World) -> None:
    bill_one_cycle(db, world)
    payload = reporting.utilisation(db)
    row = payload["carriers"][0]
    assert row["carrier"] == world.carrier
    assert row["teu"] == 2
    assert row["elapsed_days"] == 7
    assert row["billable_days"] == 2
    assert row["teu_days"] == 14
    assert row["free_time_share_pct"] == 71.4


def test_export_periods_writes_a_readable_csv(db: Database, world: World, tmp_path: Path) -> None:
    import csv

    from demurly.domain.csv_export import PERIOD_EXPORT_COLUMNS, export_periods

    bill_one_cycle(db, world)
    target = tmp_path / "periods.csv"
    result = export_periods(db, path=target, customer_code=world.customer)
    assert result["rows"] == 1
    with target.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert tuple(rows[0].keys()) == PERIOD_EXPORT_COLUMNS
    assert rows[0]["container"] == world.container
    assert rows[0]["amount"] == "30.00"
    assert rows[0]["billable_days"] == "2"


def test_export_periods_refuses_an_existing_file(db: Database, tmp_path: Path) -> None:
    from demurly.domain.csv_export import export_periods

    target = tmp_path / "periods.csv"
    target.write_text("x", encoding="utf-8")
    with pytest.raises(DemurlyError) as caught:
        export_periods(db, path=target)
    assert caught.value.code is ErrorCode.DATABASE_EXISTS


def test_overdue_report_lists_late_invoices(db: Database, world: World) -> None:
    bill_one_cycle(db, world)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    payload = reporting.overdue(db, as_of="2026-03-01")
    assert payload["invoices"][0]["days_late"] == 6
    assert payload["outstanding_cents"] == 3000
    assert reporting.overdue(db, as_of="2026-02-01")["invoices"] == []


def test_overdue_ignores_a_paid_invoice(db: Database, world: World) -> None:
    bill_one_cycle(db, world)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        amount="30.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TRX-9",
    )
    assert reporting.overdue(db, as_of="2026-03-01")["invoices"] == []


def test_monthly_pack_gathers_the_month(db: Database, world: World) -> None:
    bill_one_cycle(db, world)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    pack = reporting.monthly_pack(db, month="2026-01")
    assert pack["window"] == ["2026-01-01", "2026-01-31"]
    assert pack["periods"][0]["charge_kind"] == "demurrage"
    assert pack["invoices"]["count"] == 1
    assert pack["invoices"]["total"] == "30.00"
    assert pack["overdue"]["invoices"] == 0


def test_monthly_pack_refuses_a_bad_month(db: Database) -> None:
    with pytest.raises(DemurlyError) as caught:
        reporting.monthly_pack(db, month="2026-13")
    assert caught.value.code is ErrorCode.INVALID_VALUE
    with pytest.raises(DemurlyError):
        reporting.monthly_pack(db, month="January")


def test_metrics_export_prometheus_text(db: Database, world: World) -> None:
    bill_one_cycle(db, world)
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    values = reporting.metrics(db)
    assert values["containers_total"] == 1
    assert values["invoices_open"] == 1
    assert values["invoiced_cents"] == 3000
    text = reporting.prometheus_text(values)
    assert "# TYPE demurly_containers_total gauge" in text
    assert "demurly_invoiced_cents 3000" in text
    assert text.endswith("\n")


def test_holiday_import_accepts_good_rows_and_reports_bad_ones(
    db: Database, world: World, tmp_path: Path
) -> None:
    from demurly.domain.csv_io import import_holidays
    from demurly.store import organisation

    path = tmp_path / "holidays.csv"
    path.write_text(
        "day,name\n"
        "2026-01-07,Coptic Christmas\n"
        "2026-01-07,Repeated row\n"
        "not-a-date,Broken\n"
        "2026-01-25,,\n"
        "2026-01-25,Revolution Day\n",
        encoding="utf-8",
    )
    report = import_holidays(db, actor="desk", location_code=world.port, path=path)
    assert report.accepted == 2
    codes = [item["code"] for item in report.rejected]
    assert codes == [
        ErrorCode.DUPLICATE.code,
        ErrorCode.INVALID_DATE.code,
        ErrorCode.MISSING_FIELD.code,
    ]
    location = organisation.get_location(db.connection, world.port)
    stored = organisation.list_holidays(db.connection, int(location["id"]))
    assert {row["day"] for row in stored} == {"2026-01-07", "2026-01-25"}


def test_holiday_import_refuses_unknown_columns(db: Database, world: World, tmp_path: Path) -> None:
    from demurly.domain.csv_io import import_holidays

    path = tmp_path / "holidays.csv"
    path.write_text("day,name,colour\n2026-01-07,Coptic Christmas,red\n", encoding="utf-8")
    with pytest.raises(DemurlyError) as caught:
        import_holidays(db, actor="desk", location_code=world.port, path=path)
    assert caught.value.code is ErrorCode.UNKNOWN_COLUMN


def test_the_period_export_names_the_carrier_and_which_table_priced_it(
    db: Database, world: World, tmp_path: Path
) -> None:
    import csv as csv_module

    from demurly.domain.csv_export import export_periods
    from demurly.domain.negotiated import register_customer_tariff

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    register_customer_tariff(
        db,
        actor="pricing",
        customer_code=world.customer,
        type_code=world.type_code,
        kind=ChargeKind.DETENTION,
        free_days=2,
        day_basis=DayBasis.CALENDAR,
        tiers=[{"from_day": 1, "to_day": None, "per_day_cents": 700}],
    )
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DETENTION,
    )
    path = tmp_path / "periods.csv"
    export_periods(db, path=path)
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv_module.DictReader(handle))
    assert {row["charge_kind"]: row["priced_by"] for row in rows} == {
        "demurrage": "published",
        "detention": "negotiated",
    }
    assert {row["carrier"] for row in rows} == {world.carrier}


def test_the_statement_export_writes_one_row_per_open_invoice(
    db: Database, world: World, tmp_path: Path
) -> None:
    import csv as csv_module

    from demurly.domain.csv_export_accounting import export_statement

    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="billing", customer_code=world.customer, issued_on="2026-01-24")
    path = tmp_path / "statement.csv"
    result = export_statement(db, path=path, customer_code=world.customer, as_of="2026-03-15")
    assert result["rows"] == 1
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv_module.DictReader(handle))
    assert rows[0]["total"] == "30.00"
    assert rows[0]["outstanding"] == "30.00"
    assert int(rows[0]["days_late"]) >= 0
    if os.name != "nt":  # Windows has no owner-only mode bits
        assert path.stat().st_mode & 0o777 == 0o600


def test_the_statement_export_refuses_to_overwrite(
    db: Database, world: World, tmp_path: Path
) -> None:
    from demurly.domain.csv_export_accounting import export_statement

    path = tmp_path / "statement.csv"
    path.write_text("kept\n", encoding="utf-8")
    with pytest.raises(DemurlyError) as caught:
        export_statement(db, path=path, customer_code=world.customer, as_of="2026-02-15")
    assert caught.value.code is ErrorCode.DATABASE_EXISTS
    assert path.read_text(encoding="utf-8") == "kept\n"


def test_the_revenue_report_answers_for_one_customer(db: Database, world: World) -> None:
    """One account's billing history, not the whole book's."""
    from money_helpers import bill

    ship(db, world)
    bill(db, world)
    book = reporting.revenue(db)
    mine = reporting.revenue(db, customer_code=world.customer)
    assert mine["customer"] == world.customer
    assert [row["invoices"] for row in mine["months"]] == [
        row["invoices"] for row in book["months"]
    ]
    assert reporting.revenue(db, customer_code="NOBODY")["months"] == []


def test_the_revenue_command_takes_the_customer_flag(tmp_path, capsys) -> None:
    """The flag reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "revenue", "--customer", "ACME"]) == 0
    assert "customer\tACME" in capsys.readouterr().out


def test_the_revenue_report_says_the_customer_it_was_asked_about(db: Database) -> None:
    """An empty month list must not read as an empty book."""
    empty = reporting.revenue(db, customer_code="NOBODY")
    assert empty["months"] == []
    assert empty["customer"] == "NOBODY"
    assert empty["window"] is None
    assert empty["kinds"] == []
    assert reporting.revenue(db)["customer"] is None


def test_the_revenue_report_answers_for_a_window(db: Database, world: World) -> None:
    """A quarter is a window of months, not the whole book."""
    from money_helpers import bill

    ship(db, world)
    bill(db, world)
    inside = reporting.revenue(db, start_on="2026-01-01", end_on="2026-01-31")
    assert [row["month"] for row in inside["months"]] == ["2026-01"]
    assert inside["window"] == ["2026-01-01", "2026-01-31"]
    assert reporting.revenue(db, start_on="2026-02-01")["months"] == []
    assert reporting.revenue(db, end_on="2025-12-31")["months"] == []


def test_the_revenue_command_takes_the_window(tmp_path, capsys) -> None:
    """The window reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "report", "revenue", "--from", "2026-01-01"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "--json", "report", "revenue", "--to", "2026-12-31"]) == 0
    assert '"window"' in capsys.readouterr().out


def test_the_revenue_report_can_split_the_money_by_charge_kind(db: Database, world: World) -> None:
    """Demurrage and detention are argued separately, so the money is split."""
    from money_helpers import bill

    ship(db, world)
    bill(db, world)
    payload = reporting.revenue(db, by_kind=True)
    assert payload["by_kind"] is True
    assert [row["charge_kind"] for row in payload["kinds"]] == ["demurrage"]
    assert payload["kinds"][0]["amount"] == "30.00"
    assert payload["kinds"][0]["invoices"] == 1
    quiet = reporting.revenue(db)
    assert quiet["by_kind"] is False
    assert quiet["kinds"] == []


def test_the_revenue_command_takes_the_kind_split(tmp_path, capsys) -> None:
    """The split reaches the report through the real parser."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "--json", "report", "revenue", "--by-kind"]) == 0
    assert '"by_kind": true' in capsys.readouterr().out


def test_the_revenue_report_splits_the_money_by_customer(db: Database, world: World) -> None:
    """A manager asking who the revenue came from gets one line per account."""
    from money_helpers import bill

    ship(db, world)
    bill(db, world)
    payload = reporting.revenue(db)
    assert [row["customer"] for row in payload["customers"]] == [world.customer]
    assert payload["customers"][0]["amount"] == "30.00"
    assert payload["customers"][0]["invoices"] == 1
    assert reporting.revenue(db, start_on="2026-02-01")["customers"] == []


def test_the_invoice_list_can_keep_only_the_big_ones(tmp_path, capsys) -> None:
    """A clerk hunting real money should not read a page of small invoices."""
    from demurly.cli.main import main

    db = tmp_path / "desk.db"
    assert main(["--db", str(db), "init"]) == 0
    capsys.readouterr()
    assert main(["--db", str(db), "--json", "invoice", "list", "--min-amount", "100.00"]) == 0
    assert capsys.readouterr().out.strip() == "[]"
    assert main(["--db", str(db), "--json", "invoice", "list"]) == 0
    assert capsys.readouterr().out.strip() == "[]"


def test_the_unbilled_money_splits_by_charge_kind(db: Database, world: World) -> None:
    """Demurrage and detention go wrong for different reasons."""
    bill_one_cycle(db, world)
    kinds = {row["kind"]: row for row in receivables.unbilled(db)["by_kind"]}
    assert kinds["demurrage"]["periods"] == 1
    assert kinds["demurrage"]["unbilled"] != "0.00"


def test_the_kind_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    from demurly.cli.main import main

    bill_one_cycle(db, world)
    assert main(["--db", str(db.path), "report", "unbilled", "--by-kind"]) == 0
    assert "demurrage" in capsys.readouterr().out


def test_the_billed_money_splits_by_the_carrier_behind_it(db: Database, world: World) -> None:
    """An invoice goes to a customer, but the trade behind it belongs to a carrier."""
    from demurly.domain.invoices import create_invoice

    bill_one_cycle(db, world)
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    rows = reporting.revenue_by_carrier(db)
    assert rows[0]["carrier"] == world.carrier
    assert rows[0]["amount_cents"] == 3000
    assert rows[0]["share"] == 100.0


def test_the_carrier_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    from demurly.cli.main import main
    from demurly.domain.invoices import create_invoice

    bill_one_cycle(db, world)
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    assert main(["--db", str(db.path), "report", "revenue", "--by-carrier"]) == 0
    assert world.carrier in capsys.readouterr().out
