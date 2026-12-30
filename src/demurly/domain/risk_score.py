"""One number per account, so the desk knows who to look at first.

The signals are all on other reports: how much is overdue, how late the oldest
invoice is, how many cheques came back, how many promises were broken, how much
of the limit is used and whether the account is frozen. Each one is a fact and
none of them is a ranking, so a controller holding five reports sorts them by
memory. This puts them on one line per account and scores them, so the first name
on the list is the one worth a call today.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.fragments import OWED_BY_THIS_CUSTOMER, compose
from demurly.store.query import fetch_all

# What each signal is worth: money late matters most, and a returned cheque says
# more about the next payment than any amount does.
WEIGHTS = {
    "overdue": 40,
    "age": 20,
    "bounces": 15,
    "broken_promises": 15,
    "limit_used": 10,
}


def risk_scores(db: Database, *, as_of: str) -> dict[str, Any]:
    """Accounts ranked by how likely the next payment is to be a problem.

    The score is a share of a hundred and every part of it is named, so the person
    reading it can argue with one line instead of with the whole number. An account
    the desk has already stopped scores as high as it can: the desk has made its
    own judgement, and the list should agree with it rather than re-rank it.
    """
    conn = db.connection
    rows = fetch_all(
        conn,
        compose(
            """
        SELECT cu.code AS customer_code, cu.name AS name, cu.active AS active,
               cu.segment AS segment, cu.credit_limit_cents AS limit_cents,
               """,
            OWED_BY_THIS_CUSTOMER,
            """
               AS outstanding_cents,
               COALESCE((SELECT MAX(julianday(:as_of) - julianday(v.due_on))
                         FROM invoices v
                         WHERE v.customer_id = cu.id AND v.status IN ('issued', 'partially_paid')),
                         0) AS oldest_days,
               (SELECT COUNT(*) FROM cheques ch
                 WHERE ch.customer_id = cu.id AND ch.status = 'bounced') AS bounces,
               (SELECT COUNT(*) FROM payment_promises pr
                 JOIN invoices v ON v.id = pr.invoice_id
                 WHERE v.customer_id = cu.id AND pr.broken_on IS NOT NULL) AS broken_promises,
               (SELECT COUNT(*) FROM disputes d
                 JOIN charge_periods p ON p.id = d.period_id
                 JOIN bookings b ON b.id = p.booking_id
                 WHERE b.customer_id = cu.id AND d.status = 'open') AS open_disputes,
               (SELECT COUNT(*) FROM credit_holds h
                 WHERE h.customer_id = cu.id AND h.released_on IS NULL) AS held
        FROM customers cu
        """,
        ),
        {"as_of": as_of},
    )
    accounts: list[dict[str, Any]] = []
    for row in rows:
        outstanding = int(row["outstanding_cents"] or 0)
        oldest = max(0, int(row["oldest_days"] or 0))
        limit = int(row["limit_cents"] or 0)
        used = min(1.0, outstanding / limit) if limit else (1.0 if outstanding else 0.0)
        parts = {
            "overdue": _scale(outstanding, 100000),
            "age": _scale(oldest, 90),
            "bounces": min(1.0, int(row["bounces"]) / 2),
            "broken_promises": min(1.0, int(row["broken_promises"]) / 2),
            "limit_used": used,
        }
        score = round(sum(WEIGHTS[key] * value for key, value in parts.items()), 1)
        held = int(row["held"]) > 0
        accounts.append(
            {
                "customer": row["customer_code"],
                "name": row["name"],
                "segment": str(row["segment"] or ""),
                "active": bool(row["active"]),
                "held": held,
                "score": 100.0 if held else score,
                "overdue_cents": outstanding,
                "overdue": format_cents(outstanding),
                "oldest_days": oldest,
                "bounces": int(row["bounces"]),
                "broken_promises": int(row["broken_promises"]),
                "open_disputes": int(row["open_disputes"]),
                "limit_used": round(used * 100, 1),
                "parts": {key: round(WEIGHTS[key] * value, 1) for key, value in parts.items()},
                "reason": _reason(held, parts),
            }
        )
    accounts.sort(key=lambda row: (-float(row["score"]), -int(row["overdue_cents"])))
    segments = _by_segment(accounts)
    return {
        "as_of": as_of,
        "accounts": accounts,
        "count": len(accounts),
        "watch": sum(1 for row in accounts if float(row["score"]) >= 50),
        "overdue_cents": sum(int(row["overdue_cents"]) for row in accounts),
        "weights": WEIGHTS,
        "by_segment": segments,
    }


def _scale(value: int, full: int) -> float:
    """A number as a share of the point where it stops being unusual."""
    if full <= 0:
        return 0.0
    return min(1.0, max(0.0, value / full))


def _reason(held: bool, parts: dict[str, float]) -> str:
    """The one line that explains the score, so nobody has to read the arithmetic."""
    if held:
        return "the account is stopped"
    worst = max(parts.items(), key=lambda item: item[1])
    if worst[1] <= 0:
        return "nothing to look at"
    words = {
        "overdue": "money is late",
        "age": "the oldest bill is old",
        "bounces": "cheques came back",
        "broken_promises": "promises were broken",
        "limit_used": "the limit is used up",
    }
    return words[worst[0]]


__all__ = ["WEIGHTS", "risk_scores"]


def _by_segment(accounts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The same signals read per trade, so a risky segment is visible as a segment.

    The score is an average of the accounts in the segment, because a segment with
    one bad account should not outrank a segment where every account is bad.
    """

    buckets: dict[str, dict[str, Any]] = {}
    for row in accounts:
        segment = str(row.get("segment") or "")
        bucket = buckets.setdefault(
            segment,
            {"segment": segment, "accounts": 0, "score_total": 0.0, "overdue_cents": 0, "watch": 0},
        )
        bucket["accounts"] = int(bucket["accounts"]) + 1
        bucket["score_total"] = float(bucket["score_total"]) + float(row["score"])
        bucket["overdue_cents"] = int(bucket["overdue_cents"]) + int(row["overdue_cents"])
        if float(row["score"]) >= 50:
            bucket["watch"] = int(bucket["watch"]) + 1
    rows = [
        {
            "segment": bucket["segment"],
            "accounts": bucket["accounts"],
            "average_score": round(float(bucket["score_total"]) / int(bucket["accounts"]), 1)
            if int(bucket["accounts"])
            else 0.0,
            "watch": bucket["watch"],
            "overdue": format_cents(int(bucket["overdue_cents"])),
        }
        for bucket in buckets.values()
    ]
    rows.sort(key=lambda row: -float(row["average_score"]))
    return rows
