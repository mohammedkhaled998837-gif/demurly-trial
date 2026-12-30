"""Bulk setup: ports and carriers from files, before anything else exists."""

from __future__ import annotations

from pathlib import Path

from demurly.domain.csv_io import import_carriers, import_locations
from demurly.specs.errors import ErrorCode
from demurly.store import organisation
from demurly.store.db import Database


def _write(tmp_path: Path, name: str, header: str, rows: list[list[str]]) -> Path:
    import csv

    path = tmp_path / name
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header.split(","))
        writer.writerows(rows)
    return path


def test_ports_and_depots_land(db: Database, tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "locations.csv",
        "code,name,kind,country_code",
        [["EGALY", "Alexandria", "port", "EG"], ["EGALY-DEPOT", "Alexandria depot", "depot", ""]],
    )
    report = import_locations(db, actor="ops", path=path)
    assert report.ok
    assert report.accepted == 2
    assert organisation.get_location(db.connection, "EGALY")["country_code"] == "EG"
    assert organisation.get_location(db.connection, "EGALY-DEPOT")["kind"] == "depot"


def test_an_unknown_kind_is_refused_by_line(db: Database, tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "locations.csv",
        "code,name,kind,country_code",
        [["XXX", "Nowhere", "moonbase", ""], ["EGALY", "Alexandria", "port", "EG"]],
    )
    report = import_locations(db, actor="ops", path=path)
    assert not report.ok
    assert report.rejected[0]["line"] == 2
    assert report.rejected[0]["code"] == ErrorCode.UNKNOWN_TOKEN.code
    assert report.accepted == 1


def test_a_port_already_registered_is_refused_by_line(db: Database, tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "locations.csv",
        "code,name,kind,country_code",
        [["EGALY", "Alexandria", "port", "EG"], ["EGALY", "Alexandria again", "port", "EG"]],
    )
    report = import_locations(db, actor="ops", path=path)
    assert not report.ok
    assert report.rejected[0]["line"] == 3
    assert report.rejected[0]["code"] == ErrorCode.DUPLICATE.code


def test_carriers_land(db: Database, tmp_path: Path) -> None:
    path = _write(tmp_path, "carriers.csv", "code,name", [["MAEU", "Maersk"], ["MSCU", "MSC"]])
    report = import_carriers(db, actor="ops", path=path)
    assert report.ok
    assert report.accepted == 2
    assert organisation.get_carrier(db.connection, "MSCU")["name"] == "MSC"
