"""How far ahead of its due day each cheque was written."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all

BANDS: tuple[tuple[str, int, int | None], ...] = (
    ("same week", 0, 7),
    ("up to a month", 8, 30),
    ("up to a quarter", 31, 90),
    ("beyond a quarter", 91, None),
)


def cheque_lag(db: Database) -> dict[str, Any]:
    """Cheques banded by the days between the drawer taking them and their due day.

    A post-dated cheque is a promise in paper form, and the further out it is dated the
    longer the desk is carrying the customer. The bands are fixed so one month can be
    put against the next, and cancelled cheques are left out because they were never
    money.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT CAST(julianday(due_on) - julianday(received_on) AS INTEGER) AS lag_days,
               amount_cents,
               status
        FROM cheques
        WHERE status <> 'cancelled'
        """,
        {},
    )
    lags = [(int(row["lag_days"]), int(row["amount_cents"])) for row in rows]
    grand = sum(cents for _, cents in lags)
    bands: list[dict[str, Any]] = []
    for label, low, high in BANDS:
        picked = [cents for lag, cents in lags if lag >= low and (high is None or lag <= high)]
        cents = sum(picked)
        bands.append(
            {
                "band": label,
                "cheques": len(picked),
                "amount_cents": cents,
                "amount": format_cents(cents),
                "share": round(100.0 * cents / grand, 1) if grand else 0.0,
            }
        )
    longest = max((lag for lag, _ in lags), default=0)
    return {
        "bands": bands,
        "cheques": len(lags),
        "amount_cents": grand,
        "amount": format_cents(grand),
        "longest_lag_days": longest,
        "average_lag_days": round(sum(lag for lag, _ in lags) / len(lags), 1) if lags else 0.0,
    }


__all__ = ["BANDS", "cheque_lag"]
