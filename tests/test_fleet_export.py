"""The fleet and the booking register leave and come back in the same shape."""

from __future__ import annotations

from pathlib import Path

from conftest import World
from demurly.domain.csv_io import import_bookings, import_containers
from demurly.domain.register_export import export_bookings, export_containers
from demurly.store import equipment
from demurly.store.db import Database


def test_the_fleet_round_trips_into_another_ledger(
    db: Database, world: World, tmp_path: Path
) -> None:
    path = tmp_path / "containers.csv"
    result = export_containers(db, path=path)
    assert result["rows"] == 1
    assert path.read_text(encoding="utf-8").splitlines()[0] == "number,type,carrier,owner"

    from demurly.store.db import Database as Ledger

    second = Ledger.create(tmp_path / "second.db")
    try:
        from demurly.domain.registry import register_carrier, register_container_type

        register_container_type(
            second, actor="ops", code=world.type_code, name="40HC", nominal_teu=2
        )
        register_carrier(second, actor="ops", code=world.carrier, name="Maersk")
        imported = import_containers(second, actor="ops", path=path)
        assert imported.ok, imported.rejected
        moved = equipment.get_container(second.connection, world.container)
    finally:
        second.close()
    assert moved["type_code"] == world.type_code
    assert moved["carrier_code"] == world.carrier


def test_the_booking_register_round_trips(db: Database, world: World, tmp_path: Path) -> None:
    path = tmp_path / "bookings.csv"
    result = export_bookings(db, path=path)
    assert result["rows"] == 1
    assert path.read_text(encoding="utf-8").splitlines()[0] == (
        "code,customer,carrier,bl_number,vessel,voyage,opened_on,"
        "free_days_demurrage,free_days_detention"
    )

    from demurly.store.db import Database as Ledger

    second = Ledger.create(tmp_path / "second.db")
    try:
        from demurly.domain.registry import register_carrier, register_customer

        register_customer(second, actor="credit", code=world.customer, name="Acme Shipping")
        register_carrier(second, actor="ops", code=world.carrier, name="Maersk")
        imported = import_bookings(second, actor="ops", path=path)
        assert imported.ok, imported.rejected
        moved = equipment.get_booking(second.connection, world.booking)
    finally:
        second.close()
    assert moved["customer_code"] == world.customer
    assert moved["bl_number"] == equipment.get_booking(db.connection, world.booking)["bl_number"]


def test_an_export_refuses_to_replace_a_file(db: Database, world: World, tmp_path: Path) -> None:
    import pytest

    from demurly.specs.errors import DemurlyError, ErrorCode

    path = tmp_path / "containers.csv"
    export_containers(db, path=path)
    with pytest.raises(DemurlyError) as caught:
        export_containers(db, path=path)
    assert caught.value.code is ErrorCode.DATABASE_EXISTS


def test_the_booking_register_carries_the_negotiated_free_days(
    db: Database, world: World, tmp_path: Path
) -> None:
    """Extra free time agreed on a booking travels with the register."""
    from demurly.domain.bookings import adjust_free_days
    from demurly.specs.enums import ChargeKind
    from demurly.store import bookings as bookings_store

    adjust_free_days(
        db, actor="desk", code=world.booking, kind=ChargeKind.DEMURRAGE, days=3, reason="goodwill"
    )
    adjust_free_days(
        db, actor="desk", code=world.booking, kind=ChargeKind.DETENTION, days=-1, reason="late"
    )
    path = tmp_path / "bookings.csv"
    export_bookings(db, path=path)
    header, row = path.read_text(encoding="utf-8").strip().splitlines()
    assert "free_days_demurrage" in header
    assert row.endswith(",3,-1")

    second = Database.create(tmp_path / "second.db")
    try:
        from demurly.domain.registry import register_carrier, register_customer

        register_carrier(second, actor="setup", code=world.carrier, name="Maersk Line")
        register_customer(second, actor="setup", code=world.customer, name="Acme Trading")
        report = import_bookings(second, actor="setup", path=path)
        assert report.rejected == []
        moved = bookings_store.get_booking(second.connection, world.booking)
        assert (
            bookings_store.free_days_adjustment(
                second.connection, booking_id=int(moved["id"]), charge_kind="demurrage"
            )
            == 3
        )
        assert (
            bookings_store.free_days_adjustment(
                second.connection, booking_id=int(moved["id"]), charge_kind="detention"
            )
            == -1
        )
    finally:
        second.close()


def test_a_booking_file_from_before_the_free_day_columns_still_imports(
    db: Database, world: World, tmp_path: Path
) -> None:
    """An older export has no free-day columns, and still lands."""
    path = tmp_path / "old.csv"
    path.write_text(
        "code,customer,carrier,bl_number,vessel,voyage,opened_on\n"
        f"BKG-OLD,{world.customer},{world.carrier},BL-1,V,1,2026-01-01\n",
        encoding="utf-8",
    )
    report = import_bookings(db, actor="setup", path=path)
    assert report.rejected == []


def test_a_bad_free_day_value_refuses_only_its_row(
    db: Database, world: World, tmp_path: Path
) -> None:
    """One wrong number is a line on the list, not a refused season."""
    path = tmp_path / "bad.csv"
    path.write_text(
        "code,customer,carrier,bl_number,vessel,voyage,opened_on,free_days_demurrage\n"
        f"BKG-2,{world.customer},{world.carrier},BL-2,V,1,2026-01-01,two\n"
        f"BKG-3,{world.customer},{world.carrier},BL-3,V,1,2026-01-01,2\n",
        encoding="utf-8",
    )
    report = import_bookings(db, actor="setup", path=path)
    assert report.accepted == 1
    assert len(report.rejected) == 1
    assert "free_days_demurrage" in report.rejected[0]["detail"]
