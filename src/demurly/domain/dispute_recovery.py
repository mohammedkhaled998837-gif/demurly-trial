"""What the desk got back from the bills customers argued about."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def dispute_recovery(db: Database) -> dict[str, Any]:
    """Disputed money by how the argument ended, with what was given up.

    The number that matters is not how many disputes were upheld but how much of the
    argued money came back: a run of small upheld disputes is noise, and one rejected
    dispute with a large waiver is the month's decision. Money on a period that was
    later voided is left out, because there is nothing to recover from it.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT d.status,
               count(*) AS disputes,
               coalesce(sum(p.amount_cents), 0) AS argued_cents,
               coalesce(sum(d.waiver_cents), 0) AS waived_cents
        FROM disputes d
        LEFT JOIN charge_periods p ON p.id = d.period_id
        WHERE p.status IS NULL OR p.status <> 'void'
        GROUP BY d.status
        ORDER BY argued_cents DESC, d.status
        """,
        {},
    )
    statuses: list[dict[str, Any]] = []
    for row in rows:
        argued = int(row["argued_cents"])
        waived = int(row["waived_cents"])
        statuses.append(
            {
                "status": row["status"],
                "disputes": int(row["disputes"]),
                "argued_cents": argued,
                "argued": format_cents(argued),
                "waived_cents": waived,
                "waived": format_cents(waived),
                "waived_share": round(100.0 * waived / argued, 1) if argued else 0.0,
                "held_cents": max(argued - waived, 0),
                "held": format_cents(max(argued - waived, 0)),
            }
        )
    argued_total = sum(int(row["argued_cents"]) for row in statuses)
    waived_total = sum(int(row["waived_cents"]) for row in statuses)
    return {
        "statuses": statuses,
        "count": len(statuses),
        "disputes": sum(int(row["disputes"]) for row in statuses),
        "argued_cents": argued_total,
        "argued": format_cents(argued_total),
        "waived_cents": waived_total,
        "waived": format_cents(waived_total),
        "held_cents": max(argued_total - waived_total, 0),
        "held": format_cents(max(argued_total - waived_total, 0)),
        "waived_share": round(100.0 * waived_total / argued_total, 1) if argued_total else 0.0,
    }


__all__ = ["dispute_recovery"]
