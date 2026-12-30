"""Opening a season of bookings from a file, before the gate log is imported."""

from __future__ import annotations

from pathlib import Path

from conftest import World
from demurly.domain.csv_io import import_bookings, import_moves
from demurly.specs.errors import ErrorCode
from demurly.store import equipment
from demurly.store.db import Database

HEADER = "code,customer,carrier,bl_number,vessel,voyage,opened_on\n"


def _write(tmp_path: Path, name: str, header: str, rows: list[str]) -> Path:
    path = tmp_path / name
    path.write_text(header + "".join(rows), encoding="utf-8")
    return path


def test_a_season_of_bookings_lands(db: Database, world: World, tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "bookings.csv",
        HEADER,
        [
            f"BKG-2,{world.customer},{world.carrier},BL-2,VSL,002,2025-12-27\n",
            f"BKG-3,{world.customer},{world.carrier},BL-3,VSL,003,2025-12-28\n",
        ],
    )
    report = import_bookings(db, actor="ops", path=path)
    assert report.ok
    assert report.accepted == 2
    assert equipment.get_booking(db.connection, "BKG-2")["bl_number"] == "BL-2"


def test_a_booking_code_already_open_is_refused_by_line(
    db: Database, world: World, tmp_path: Path
) -> None:
    path = _write(
        tmp_path,
        "bookings.csv",
        HEADER,
        [
            f"{world.booking},{world.customer},{world.carrier},BL-1,VSL,001,2025-12-20\n",
            f"BKG-4,{world.customer},{world.carrier},BL-4,VSL,004,2025-12-29\n",
        ],
    )
    report = import_bookings(db, actor="ops", path=path)
    assert not report.ok
    assert report.rejected[0]["line"] == 2
    assert report.rejected[0]["code"] == ErrorCode.DUPLICATE.code
    assert report.accepted == 1


def test_a_booking_for_an_unknown_customer_is_refused(
    db: Database, world: World, tmp_path: Path
) -> None:
    path = _write(
        tmp_path, "bookings.csv", HEADER, [f"BKG-9,GHOST,{world.carrier},BL-9,VSL,009,2025-12-20\n"]
    )
    report = import_bookings(db, actor="ops", path=path)
    assert not report.ok
    assert report.rejected[0]["code"] == ErrorCode.NOT_FOUND.code


def test_the_moves_import_lands_once_the_booking_exists(
    db: Database, world: World, tmp_path: Path
) -> None:
    moves = _write(
        tmp_path,
        "moves.csv",
        "container,booking,kind,location,occurred_on,note\n",
        [
            f"{world.container},{world.booking},discharge,{world.port},2026-01-01,arrived\n",
            f"{world.container},{world.booking},gate_out,{world.port},2026-01-11,picked up\n",
        ],
    )
    report = import_moves(db, actor="ops", path=moves)
    assert report.ok, report.rejected
    assert report.accepted == 2
