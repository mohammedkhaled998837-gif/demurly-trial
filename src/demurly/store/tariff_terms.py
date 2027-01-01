"""Which terms of a tariff were in force on a day.

A tariff keeps one row with its newest terms. Each change leaves the terms it
replaced in ``tariff_history`` with the first day the new ones count, so a clock
is always priced on the terms of the day it started.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from demurly.domain.dates import format_date, parse_date
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import utc_now
from demurly.store.query import fetch_all, find_one

CARRIER = "tariffs"
CUSTOMER = "customer_tariffs"

_KEEP = {
    CARRIER: """INSERT INTO tariff_history
        (source,tariff_id,day,free_days,day_basis,tiers_json,active)
        SELECT 'tariffs',id,:day,free_days,day_basis,tiers_json,coalesce(:active,active)
        FROM tariffs WHERE id=:id""",
    CUSTOMER: """INSERT INTO tariff_history
        (source,tariff_id,day,free_days,day_basis,tiers_json,active)
        SELECT 'customer_tariffs',id,:day,free_days,day_basis,tiers_json,coalesce(:active,active)
        FROM customer_tariffs WHERE id=:id""",
}


def keep_terms(
    conn: sqlite3.Connection,
    source: str,
    tariff_id: int,
    effective_on: str | None,
    *,
    active: int | None = None,
) -> str:
    """Store the terms that end, and return the first day of the ones that follow."""
    day = (
        utc_now()[:10]
        if effective_on is None
        else format_date(parse_date(effective_on, field="from"))
    )
    last = conn.execute(
        "SELECT max(day) FROM tariff_history WHERE source=? AND tariff_id=?", (source, tariff_id)
    ).fetchone()[0]
    if last is not None and day < last:
        raise DemurlyError(
            ErrorCode.INVALID_DATE,
            f"these terms already changed from {last}. Use --from {last} or later.",
            field="from",
        )
    conn.execute(_KEEP[source], {"id": tariff_id, "day": day, "active": active})
    return day


def terms_on(
    conn: sqlite3.Connection, source: str, tariff: dict[str, Any] | None, day: str
) -> dict[str, Any] | None:
    """The tariff with the terms it had on a day, or nothing if it was not in force."""
    if tariff is None:
        return None
    old = find_one(
        conn,
        """SELECT free_days,day_basis,tiers_json,active FROM tariff_history
        WHERE source=:source AND tariff_id=:id AND day>:day ORDER BY id LIMIT 1""",
        {"source": source, "id": int(tariff["id"]), "day": day},
    )
    terms = tariff if old is None else {**tariff, **old}
    return terms if terms["active"] else None


def price_list(
    conn: sqlite3.Connection, source: str, tariffs: list[dict[str, Any]], *, everything: bool
) -> list[dict[str, Any]]:
    """Every tariff with the days its terms count: today's price and each one agreed ahead.

    A tariff row holds its newest terms, which may not have started. One line per set of
    terms says which price is in force, until which day, and what follows. Terms that are
    over and tariffs that were retired are left out unless ``everything`` is asked for.
    """
    today = utc_now()[:10]
    lines = []
    for tariff in tariffs:
        since: str | None = None
        for old in fetch_all(
            conn,
            """SELECT day,free_days,day_basis,tiers_json,active FROM tariff_history
            WHERE source=:source AND tariff_id=:id ORDER BY id""",
            {"source": source, "id": int(tariff["id"])},
        ):
            day = str(old.pop("day"))
            if since is not None and day <= since:
                continue
            last = date.fromisoformat(day) - timedelta(days=1)
            lines.append({**tariff, **old, "valid_from": since, "valid_to": last.isoformat()})
            since = day
        lines.append({**tariff, "valid_from": since, "valid_to": None})
    shown = []
    for line in lines:
        if line["valid_to"] is not None and line["valid_to"] < today:
            line["status"] = "ended"
        elif line["valid_from"] is not None and line["valid_from"] > today:
            line["status"] = "starts later"
        else:
            line["status"] = "in force"
        if not line["active"]:
            line["status"] = "no price"
        if everything or line["status"] in ("in force", "starts later"):
            shown.append(line)
    return shown
