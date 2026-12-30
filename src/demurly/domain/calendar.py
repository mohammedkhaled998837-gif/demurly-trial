"""Day counting: calendar days, or working days against a port's holiday list.

Free time is the part of a contract customers argue about most, so the counting
rule is explicit in the tariff and the holidays come from the location where the
clock started. A working-day clock that ignores a public holiday is a refund
waiting to happen.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from demurly.domain.dates import days_between, format_date, parse_date
from demurly.specs.enums import DayBasis

WEEKEND_DAYS = frozenset({5, 6})


def holidays_for(conn: sqlite3.Connection, location_id: int) -> frozenset[date]:
    """Every holiday registered for a location."""
    rows = conn.execute(
        "SELECT day FROM holidays WHERE location_id = :id", {"id": location_id}
    ).fetchall()
    return frozenset(parse_date(row["day"], field="holiday") for row in rows)


def elapsed_days(start: date, end: date, *, basis: DayBasis, holidays: frozenset[date]) -> int:
    """Days that count between two events, excluding the start day itself."""
    if end < start:
        raise ValueError("a clock cannot end before it starts")
    if basis is DayBasis.CALENDAR:
        return days_between(start, end)
    return working_days_between(start, end, holidays)


def working_days_between(start: date, end: date, holidays: frozenset[date]) -> int:
    """Working days after ``start`` up to and including ``end``."""
    if end < start:
        raise ValueError("a clock cannot end before it starts")
    total = 0
    current = start.toordinal() + 1
    last = end.toordinal()
    while current <= last:
        day = date.fromordinal(current)
        if day.weekday() not in WEEKEND_DAYS and day not in holidays:
            total += 1
        current += 1
    return total


def register_holiday(conn: sqlite3.Connection, *, location_id: int, day: str, name: str) -> int:
    """Add one holiday to a location's calendar."""
    cleaned = format_date(parse_date(day, field="day"))
    cursor = conn.execute(
        "INSERT INTO holidays (location_id, day, name) VALUES (:location, :day, :name)",
        {"location": location_id, "day": cleaned, "name": name},
    )
    return int(cursor.lastrowid or 0)


def stopped_days(start: date, end: date, stops: list[tuple[date, date]]) -> int:
    """Days inside the clock that a stop covers, with overlaps counted once.

    A stop that begins before the clock or ends after it is clipped to the clock,
    because time outside the clock is not billed in the first place.
    """
    covered: set[int] = set()
    for stop_start, stop_end in stops:
        first = max(start.toordinal() + 1, stop_start.toordinal())
        last = min(end.toordinal(), stop_end.toordinal())
        covered.update(range(first, last + 1))
    return len(covered)


def billable_elapsed(
    start: date,
    end: date,
    *,
    basis: DayBasis,
    holidays: frozenset[date],
    stops: list[tuple[date, date]],
) -> int:
    """Elapsed days with stopped days taken out, never below zero."""
    elapsed = elapsed_days(start, end, basis=basis, holidays=holidays)
    return max(0, elapsed - stopped_days(start, end, stops))
