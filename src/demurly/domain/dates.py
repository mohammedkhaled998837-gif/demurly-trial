"""Calendar arithmetic for charge clocks, due dates and ageing buckets.

Dates are calendar dates, never instants: a container leaves on a day, and a
timezone shift must not move that day. Instants (audit timestamps) live in
``store.db`` as UTC with an explicit offset and are never mixed with these.
"""

from __future__ import annotations

from datetime import date, timedelta

from demurly.specs.errors import DemurlyError, ErrorCode

ISO_DATE_LENGTH = 10


def parse_date(raw: str, *, field: str) -> date:
    """Parse a strict ``YYYY-MM-DD`` date or refuse with the field name."""
    text = raw.strip()
    if len(text) != ISO_DATE_LENGTH or "W" in text.upper():
        raise DemurlyError(
            ErrorCode.INVALID_DATE,
            f"{field} must be an ISO date (YYYY-MM-DD); got {raw!r}",
            field=field,
        )
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise DemurlyError(
            ErrorCode.INVALID_DATE,
            f"{field} is not a real calendar date: {raw!r}",
            field=field,
        ) from exc


def format_date(value: date) -> str:
    """Render a date in the ledger's storage form."""
    return value.isoformat()


def add_days(value: date, days: int) -> date:
    """Shift a date by a whole number of days, which may be negative."""
    return value + timedelta(days=days)


def days_between(start: date, end: date) -> int:
    """Signed number of days from ``start`` to ``end``."""
    return (end - start).days


def is_before(start: date, end: date) -> bool:
    """True when ``start`` falls strictly before ``end``."""
    return start < end


def month_key(value: date) -> str:
    """``YYYY-MM`` bucket used by revenue and volume reports."""
    return f"{value.year:04d}-{value.month:02d}"


def period_end(start: date, days: int) -> date:
    """Last day of a period that begins on ``start`` and lasts ``days`` days."""
    if days <= 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"a period needs at least one day; got {days}",
            field="days",
        )
    return start + timedelta(days=days - 1)


def overlapping(start: date, end: date, other_start: date, other_end: date) -> bool:
    """True when two inclusive date ranges share at least one day."""
    return start <= other_end and other_start <= end


def event_date(raw: str, *, field: str) -> date:
    """An actual event cannot be posted in advance."""
    from demurly.store.db import now

    day = parse_date(raw, field=field)
    today = now().date()
    if day > today:
        raise DemurlyError(
            ErrorCode.INVALID_DATE,
            f"{field} {raw} is in the future. Use the actual day through {today}.",
            field=field,
        )
    return day
