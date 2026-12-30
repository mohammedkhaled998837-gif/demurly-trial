"""Month windows, so every monthly report counts the same months.

Two reports that disagree about where a month starts will disagree about the money
in it, and the disagreement shows up as a difference nobody can trace. The window is
the calendar month, oldest first, ending with the month the report is dated in.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date


def months_back(day: date, months: int) -> list[tuple[str, date, date]]:
    """The month windows to report, oldest first, ending with the month of the day."""
    out: list[tuple[str, date, date]] = []
    year, month = day.year, day.month
    for _ in range(max(1, months)):
        first = date(year, month, 1)
        last = date(year, month, monthrange(year, month)[1])
        out.append((f"{year:04d}-{month:02d}", first, last))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return list(reversed(out))


__all__ = ["months_back"]
