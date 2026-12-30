"""Who takes the promises, and how many of theirs hold."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def promise_takers(db: Database) -> dict[str, Any]:
    """Promises per person who took them, with how many were kept.

    A promise is a date somebody agreed to on the desk's behalf, and the share that
    holds is the only record of whether that person is taking dates a customer can
    meet. The report is about the agreement, not the collection: a low share means the
    dates were too optimistic rather than that the money was never chased.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT p.created_by, p.amount_cents, p.kept_on, p.broken_on
        FROM payment_promises p
        JOIN invoices v ON v.id = p.invoice_id
        WHERE v.status <> 'void'
        ORDER BY p.id
        """,
        {},
    )
    buckets: dict[str, dict[str, Any]] = {}
    for row in rows:
        who = str(row["created_by"] or "not recorded")
        bucket = buckets.setdefault(
            who,
            {
                "taken_by": who,
                "promises": 0,
                "kept": 0,
                "broken": 0,
                "open": 0,
                "cents": 0,
            },
        )
        bucket["promises"] = int(bucket["promises"]) + 1
        bucket["cents"] = int(bucket["cents"]) + int(row["amount_cents"])
        if row["kept_on"] is not None:
            bucket["kept"] = int(bucket["kept"]) + 1
        elif row["broken_on"] is not None:
            bucket["broken"] = int(bucket["broken"]) + 1
        else:
            bucket["open"] = int(bucket["open"]) + 1
    takers: list[dict[str, Any]] = []
    for bucket in buckets.values():
        settled = int(bucket["kept"]) + int(bucket["broken"])
        takers.append(
            {
                "taken_by": bucket["taken_by"],
                "promises": bucket["promises"],
                "kept": bucket["kept"],
                "broken": bucket["broken"],
                "open": bucket["open"],
                "kept_share": round(100.0 * int(bucket["kept"]) / settled, 1) if settled else 0.0,
                "amount": format_cents(int(bucket["cents"])),
                "amount_cents": int(bucket["cents"]),
            }
        )
    takers.sort(key=lambda row: (-int(row["promises"]), str(row["taken_by"])))
    settled_total = sum(int(row["kept"]) + int(row["broken"]) for row in takers)
    return {
        "takers": takers,
        "count": len(takers),
        "promises": sum(int(row["promises"]) for row in takers),
        "kept": sum(int(row["kept"]) for row in takers),
        "kept_share": round(100.0 * sum(int(row["kept"]) for row in takers) / settled_total, 1)
        if settled_total
        else 0.0,
    }


__all__ = ["promise_takers"]
