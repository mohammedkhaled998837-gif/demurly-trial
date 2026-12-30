"""How early or late the promises were kept, against the date promised."""

from __future__ import annotations

from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all

BANDS: tuple[tuple[str, int | None, int | None], ...] = (
    ("a week early or more", None, -7),
    ("about on the day", -6, 0),
    ("a week late", 1, 7),
    ("later than a week", 8, None),
)


def promise_kept_days(db: Database) -> dict[str, Any]:
    """Kept promises banded by the days between the date promised and the day it was kept.

    A customer who keeps the date early is not the same as one who keeps it by a day and
    not the same as one who keeps it a fortnight late, and the desk's own promise-taking
    is only as good as that spread. Broken promises are counted apart rather than mixed
    in, because they never had a day to be kept on.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT CAST(julianday(kept_on) - julianday(promised_on) AS INTEGER) AS days
        FROM payment_promises
        WHERE kept_on IS NOT NULL
        """,
        {},
    )
    days = [int(row["days"]) for row in rows]
    broken = fetch_all(
        db.connection,
        "SELECT count(*) AS broken FROM payment_promises WHERE broken_on IS NOT NULL",
        {},
    )
    total = len(days)
    bands: list[dict[str, Any]] = []
    for label, low, high in BANDS:
        picked = [
            value
            for value in days
            if (low is None or value >= low) and (high is None or value <= high)
        ]
        bands.append(
            {
                "band": label,
                "promises": len(picked),
                "share": round(100.0 * len(picked) / total, 1) if total else 0.0,
            }
        )
    return {
        "bands": bands,
        "kept": total,
        "broken": int(broken[0]["broken"]) if broken else 0,
        "average_days": round(sum(days) / total, 1) if total else 0.0,
        "latest_days": max(days, default=0),
    }


__all__ = ["BANDS", "promise_kept_days"]
