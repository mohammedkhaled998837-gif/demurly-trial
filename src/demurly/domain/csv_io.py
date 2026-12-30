"""CSV in and out: moves, holidays, periods and statements.

An import is one transaction with a savepoint per row: a bad row is reported and
skipped, the good rows land, and the command exits with a partial answer instead
of pretending everything worked. An export refuses to overwrite a file, because
last month's statement is not a file to replace by accident.
"""

from __future__ import annotations

import csv
from pathlib import Path

from demurly.domain.calendar import register_holiday
from demurly.domain.csv_rows import ImportReport, open_reader, row_text, run_rows
from demurly.domain.customer_import import import_customers
from demurly.domain.dates import format_date, parse_date
from demurly.domain.moves import record_move
from demurly.domain.setup_import import (
    import_bookings,
    import_carriers,
    import_locations,
    import_tariffs,
)
from demurly.specs.enums import MoveKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, organisation
from demurly.store.db import Database
from demurly.store.tables import COUNTED_TABLES

MOVE_COLUMNS = ("container", "booking", "kind", "location", "occurred_on", "note")
CONTAINER_COLUMNS = ("number", "type", "carrier", "owner")
HOLIDAY_COLUMNS = ("day", "name")


def import_moves(db: Database, *, actor: str, path: Path) -> ImportReport:
    """Import moves from a CSV file, one savepoint per row."""
    if not path.exists():
        raise DemurlyError(ErrorCode.NOT_FOUND, f"{path} does not exist", field="path")
    report = ImportReport()
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise DemurlyError(
                ErrorCode.UNPARSEABLE_ROW, "the file has no header row", field="path"
            )
        unknown = [name for name in reader.fieldnames if name not in MOVE_COLUMNS]
        if unknown:
            raise DemurlyError(
                ErrorCode.UNKNOWN_COLUMN,
                f"unknown column(s): {', '.join(sorted(unknown))}",
                field="path",
            )
        with db.transaction():
            for number, row in enumerate(reader, start=2):
                try:
                    record_move(
                        db,
                        actor=actor,
                        container_number=(row.get("container") or "").strip(),
                        booking_code=(row.get("booking") or "").strip(),
                        kind=MoveKind.parse(row.get("kind") or "", field="kind"),
                        location_code=(row.get("location") or "").strip(),
                        occurred_on=(row.get("occurred_on") or "").strip(),
                        note=(row.get("note") or "").strip(),
                    )
                except DemurlyError as error:
                    report.rejected.append(
                        {"line": number, "code": error.code.code, "detail": error.detail}
                    )
                    continue
                report.accepted += 1
    return report


def import_holidays(db: Database, *, actor: str, location_code: str, path: Path) -> ImportReport:
    """Import a port's public holidays from a CSV file, one savepoint per row."""
    handle, reader = open_reader(path, HOLIDAY_COLUMNS)
    report = ImportReport()
    seen: set[str] = set()
    try:
        with db.transaction() as conn:
            location = organisation.get_location(conn, location_code)
            for number, row in enumerate(reader, start=2):
                day = (row.get("day") or "").strip()
                name = (row.get("name") or "").strip()
                try:
                    cleaned = format_date(parse_date(day, field="day"))
                    if cleaned in seen:
                        raise DemurlyError(
                            ErrorCode.DUPLICATE,
                            f"holiday {cleaned} appears twice in the file",
                            field="day",
                        )
                    if not name:
                        raise DemurlyError(
                            ErrorCode.MISSING_FIELD, "a holiday needs a name", field="name"
                        )
                    register_holiday(conn, location_id=int(location["id"]), day=cleaned, name=name)
                except DemurlyError as error:
                    report.rejected.append(
                        {"line": number, "code": error.code.code, "detail": error.detail}
                    )
                    continue
                seen.add(cleaned)
                report.accepted += 1
            audit.record(
                conn,
                actor=actor,
                action="holiday.imported",
                entity="location",
                entity_id=int(location["id"]),
                detail={
                    "code": location["code"],
                    "accepted": report.accepted,
                    "rejected": len(report.rejected),
                },
            )
    finally:
        handle.close()
    return report


# One complete statement per counted table, built once from the literal tuple above.


def import_containers(db: Database, *, actor: str, path: Path) -> ImportReport:
    """Register a fleet from a CSV of number, type, carrier and optional owner."""
    from demurly.domain.registry import register_container

    handle, reader = open_reader(path, CONTAINER_COLUMNS)
    try:
        report = run_rows(
            reader,
            lambda row: register_container(
                db,
                actor=actor,
                number=row_text(row, "number"),
                type_code=row_text(row, "type"),
                carrier_code=row_text(row, "carrier"),
                owner_code=row_text(row, "owner") or None,
            ),
        )
    finally:
        handle.close()
    return report


COUNT_SQL = {table: f"SELECT count(*) AS total FROM {table}" for table in COUNTED_TABLES}


__all__ = [
    "ImportReport",
    "import_bookings",
    "import_carriers",
    "import_containers",
    "import_customers",
    "import_holidays",
    "import_locations",
    "import_moves",
    "import_tariffs",
    "open_reader",
    "row_text",
]
