"""Setting a desk up from files: ports, carriers, rate cards and bookings.

These are the imports a desk runs once, before the gate log starts arriving, and
they are kept apart from the month's imports because that is how they are used.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from demurly.domain.csv_rows import ImportReport, open_reader, row_text, run_rows
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database

BOOKING_COLUMNS = ("code", "customer", "carrier", "bl_number", "vessel", "voyage", "opened_on")
# Optional: the free days a desk negotiated on the booking, per charge kind. A
# file without them imports exactly as before, so an old export still lands.
BOOKING_FREE_DAY_COLUMNS = ("free_days_demurrage", "free_days_detention")
TARIFF_COLUMNS = ("carrier", "type", "kind", "free_days", "basis", "tiers")
LOCATION_COLUMNS = ("code", "name", "kind", "country_code")
CARRIER_COLUMNS = ("code", "name")


def import_bookings(db: Database, *, actor: str, path: Path) -> ImportReport:
    """Import bookings from a CSV, one savepoint per row.

    A desk opens a season of bookings at once and then imports the gate log
    against them; without this the moves import refuses every row because the
    booking it names does not exist yet.
    """

    handle, reader = open_reader(path, (*BOOKING_COLUMNS, *BOOKING_FREE_DAY_COLUMNS))
    try:
        report = run_rows(reader, lambda row: _open_and_adjust(db, actor=actor, row=row))
    finally:
        handle.close()
    return report


def _open_and_adjust(db: Database, *, actor: str, row: dict[str, Any]) -> None:
    """Open one booking and record the free days the file negotiated on it.

    A file written before the free-day columns existed has neither column, and
    imports exactly as it did. A file that carries them has each value checked on
    its own row, so one bad number refuses that row and not the season.
    """
    from demurly.domain.bookings import adjust_free_days, open_booking

    open_booking(
        db,
        actor=actor,
        code=row_text(row, "code"),
        customer_code=row_text(row, "customer"),
        carrier_code=row_text(row, "carrier"),
        bl_number=row_text(row, "bl_number"),
        vessel=row_text(row, "vessel"),
        voyage=row_text(row, "voyage"),
        opened_on=row_text(row, "opened_on"),
    )
    for column, kind in (
        ("free_days_demurrage", ChargeKind.DEMURRAGE),
        ("free_days_detention", ChargeKind.DETENTION),
    ):
        raw = row_text(row, column)
        if not raw:
            continue
        try:
            days = int(raw)
        except ValueError as error:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"{column} must be a whole number; got {raw!r}",
                field=column,
            ) from error
        if days == 0:
            continue
        adjust_free_days(
            db,
            actor=actor,
            code=row_text(row, "code"),
            kind=kind,
            days=days,
            reason="carried in with the booking file",
        )


def import_tariffs(db: Database, *, actor: str, path: Path) -> ImportReport:
    """Register a carrier's rate card from a CSV, one tariff per row.

    The tiers column is the same inline JSON `tariff add --tiers` takes, so a desk
    onboarding four carriers and three equipment types does not key twelve tables
    by hand.
    """
    import json

    from demurly.domain.tariff_admin import register_tariff
    from demurly.specs.enums import ChargeKind, DayBasis

    handle, reader = open_reader(path, TARIFF_COLUMNS)
    report = ImportReport()
    try:
        for number, row in enumerate(reader, start=2):
            try:
                tiers = json.loads(row_text(row, "tiers") or "[]")
                if not isinstance(tiers, list):
                    raise DemurlyError(
                        ErrorCode.UNPARSEABLE_ROW, "tiers must be a JSON array", field="tiers"
                    )
                register_tariff(
                    db,
                    actor=actor,
                    carrier_code=row_text(row, "carrier"),
                    type_code=row_text(row, "type"),
                    kind=ChargeKind.parse(row_text(row, "kind"), field="kind"),
                    free_days=int(row_text(row, "free_days") or 0),
                    day_basis=DayBasis.parse(row_text(row, "basis"), field="basis"),
                    tiers=tiers,
                )
            except (DemurlyError, ValueError) as error:
                code = (
                    error.code.code
                    if isinstance(error, DemurlyError)
                    else ErrorCode.INVALID_VALUE.code
                )
                report.rejected.append({"line": number, "code": code, "detail": str(error)})
                continue
            report.accepted += 1
    finally:
        handle.close()
    return report


def import_locations(db: Database, *, actor: str, path: Path) -> ImportReport:
    """Register ports, depots and warehouses from a CSV."""
    from demurly.domain.registry import register_location
    from demurly.specs.enums import LocationKind

    handle, reader = open_reader(path, LOCATION_COLUMNS)
    try:
        report = run_rows(
            reader,
            lambda row: register_location(
                db,
                actor=actor,
                code=row_text(row, "code"),
                name=row_text(row, "name"),
                kind=LocationKind.parse(row_text(row, "kind"), field="kind"),
                country_code=row_text(row, "country_code") or None,
            ),
        )
    finally:
        handle.close()
    return report


def import_carriers(db: Database, *, actor: str, path: Path) -> ImportReport:
    """Register shipping lines from a CSV."""
    from demurly.domain.registry import register_carrier

    handle, reader = open_reader(path, CARRIER_COLUMNS)
    try:
        report = run_rows(
            reader,
            lambda row: register_carrier(
                db, actor=actor, code=row_text(row, "code"), name=row_text(row, "name")
            ),
        )
    finally:
        handle.close()
    return report
