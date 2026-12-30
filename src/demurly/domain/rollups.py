"""Rolling a list of dated money rows up by the month they belong to."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents


def by_month(
    entries: list[dict[str, Any]],
    *,
    date_key: str,
    cents_key: str = "amount_cents",
    count_key: str = "count",
    extra_days_key: str | None = None,
) -> list[dict[str, Any]]:
    """One row per month, oldest first, with the count and the money behind it.

    Every report that reads a ledger by month does the same three things: take the
    month off the date, count what landed in it, and add the money up. Done by hand
    each time it drifts, and a report whose months do not line up with the others is
    a report nobody compares. When ``extra_days_key`` is given the month also carries
    the average of that day count over its rows.
    """
    buckets: dict[str, dict[str, Any]] = {}
    for entry in entries:
        month = str(entry.get(date_key, ""))[:7]
        if not month:
            continue
        bucket = buckets.setdefault(
            month,
            {
                "month": month,
                count_key: 0,
                "amount_cents": 0,
                "days": 0,
                "with_days": 0,
            },
        )
        bucket[count_key] = int(bucket[count_key]) + 1
        bucket["amount_cents"] = int(bucket["amount_cents"]) + int(entry.get(cents_key, 0) or 0)
        if extra_days_key is not None:
            bucket["days"] = int(bucket["days"]) + int(entry.get(extra_days_key, 0) or 0)
            bucket["with_days"] = int(bucket["with_days"]) + 1
    rows: list[dict[str, Any]] = []
    for month in sorted(buckets):
        bucket = buckets[month]
        row: dict[str, Any] = {
            "month": month,
            count_key: int(bucket[count_key]),
            "amount_cents": int(bucket["amount_cents"]),
            "amount": format_cents(int(bucket["amount_cents"])),
        }
        if extra_days_key is not None:
            row["average_days"] = (
                round(int(bucket["days"]) / int(bucket["with_days"]), 1)
                if int(bucket["with_days"])
                else 0.0
            )
        rows.append(row)
    return rows


__all__ = ["by_month"]
