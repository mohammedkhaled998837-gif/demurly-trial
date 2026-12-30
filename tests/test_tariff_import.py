"""A carrier rate card imported as a file, before the clocks are priced."""

from __future__ import annotations

import csv
from pathlib import Path

from conftest import World
from demurly.domain.csv_io import import_tariffs
from demurly.domain.registry import register_container_type
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import ErrorCode
from demurly.store import equipment, organisation, tariffs
from demurly.store.db import Database

HEADER = ("carrier", "type", "kind", "free_days", "basis", "tiers")
TIERS = (
    '[{"from_day":1,"to_day":5,"per_day_cents":1000},'
    '{"from_day":6,"to_day":null,"per_day_cents":2000}]'
)
NEW_TYPE = "20GP"


def _write(tmp_path: Path, rows: list[list[str]]) -> Path:
    path = tmp_path / "tariffs.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADER)
        writer.writerows(rows)
    return path


def _add_type(db: Database) -> None:
    register_container_type(db, actor="ops", code=NEW_TYPE, name="20 foot", nominal_teu=1)


def _stored(db: Database, world: World, kind: ChargeKind) -> dict | None:
    conn = db.connection
    return tariffs.find_tariff(
        conn,
        carrier_id=int(organisation.get_carrier(conn, world.carrier)["id"]),
        container_type_id=int(equipment.get_container_type(conn, NEW_TYPE)["id"]),
        charge_kind=kind,
    )


def test_a_rate_card_lands(db: Database, world: World, tmp_path: Path) -> None:
    _add_type(db)
    path = _write(tmp_path, [[world.carrier, NEW_TYPE, "demurrage", "7", "calendar", TIERS]])
    report = import_tariffs(db, actor="pricing", path=path)
    assert report.ok, report.rejected
    assert report.accepted == 1
    assert _stored(db, world, ChargeKind.DEMURRAGE)["free_days"] == 7


def test_a_broken_tier_table_is_refused_by_line(db: Database, world: World, tmp_path: Path) -> None:
    _add_type(db)
    path = _write(
        tmp_path,
        [
            [world.carrier, NEW_TYPE, "demurrage", "5", "calendar", '[{"from_day":2}]'],
            [world.carrier, NEW_TYPE, "detention", "5", "calendar", TIERS],
        ],
    )
    report = import_tariffs(db, actor="pricing", path=path)
    assert not report.ok
    assert report.rejected[0]["line"] == 2
    assert report.rejected[0]["code"] == ErrorCode.INVALID_VALUE.code
    assert report.accepted == 1
    assert _stored(db, world, ChargeKind.DETENTION) is not None


def test_a_tariff_already_on_the_books_is_refused_by_line(
    db: Database, world: World, tmp_path: Path
) -> None:
    _add_type(db)
    path = _write(
        tmp_path,
        [
            [world.carrier, NEW_TYPE, "demurrage", "5", "calendar", TIERS],
            [world.carrier, NEW_TYPE, "demurrage", "9", "calendar", TIERS],
        ],
    )
    report = import_tariffs(db, actor="pricing", path=path)
    assert not report.ok
    assert report.rejected[0]["line"] == 3
    assert report.rejected[0]["code"] == ErrorCode.DUPLICATE.code
    assert report.accepted == 1


def test_an_unknown_kind_is_refused(db: Database, world: World, tmp_path: Path) -> None:
    _add_type(db)
    path = _write(tmp_path, [[world.carrier, NEW_TYPE, "storage", "5", "calendar", TIERS]])
    report = import_tariffs(db, actor="pricing", path=path)
    assert not report.ok
    assert report.rejected[0]["code"] == ErrorCode.UNKNOWN_TOKEN.code
