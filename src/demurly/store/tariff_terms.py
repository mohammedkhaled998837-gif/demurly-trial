"""Which terms of a tariff were in force on a day.

A tariff keeps one row with its newest terms. Each change leaves the terms it
replaced in ``tariff_history`` with the first day the new ones count, so a clock
is always priced on the terms of the day it started.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.domain.dates import format_date, parse_date
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import now
from demurly.store.query import find_one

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
        now().date().isoformat()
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
