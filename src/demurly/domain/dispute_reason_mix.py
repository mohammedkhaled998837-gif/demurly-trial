"""What customers argue about, and what each argument costs."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def dispute_reason_mix(db: Database) -> dict[str, Any]:
    """Disputes grouped by the reason the customer gave, with the money at stake.

    One reason carrying most of the arguments is a rule the desk should change before
    it argues again: a free-day count keyed wrong is a training problem, and a tariff
    nobody can explain is a pricing one. Voided periods are left out, because an
    argument about a bill that no longer exists is not one the desk can lose.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT d.reason,
               count(*) AS disputes,
               coalesce(sum(p.amount_cents), 0) AS argued_cents,
               coalesce(sum(d.waiver_cents), 0) AS waived_cents
        FROM disputes d
        LEFT JOIN charge_periods p ON p.id = d.period_id
        WHERE p.status IS NULL OR p.status <> 'void'
        GROUP BY d.reason
        ORDER BY disputes DESC, argued_cents DESC, d.reason
        """,
        {},
    )
    total = sum(int(row["disputes"]) for row in rows)
    reasons: list[dict[str, Any]] = []
    for row in rows:
        disputes = int(row["disputes"])
        argued = int(row["argued_cents"])
        waived = int(row["waived_cents"])
        reasons.append(
            {
                "reason": row["reason"],
                "disputes": disputes,
                "share": round(100.0 * disputes / total, 1) if total else 0.0,
                "argued_cents": argued,
                "argued": format_cents(argued),
                "waived": format_cents(waived),
                "waived_share": round(100.0 * waived / argued, 1) if argued else 0.0,
            }
        )
    return {
        "reasons": reasons,
        "count": len(reasons),
        "disputes": total,
        "argued_cents": sum(int(row["argued_cents"]) for row in reasons),
        "argued": format_cents(sum(int(row["argued_cents"]) for row in reasons)),
    }


__all__ = ["dispute_reason_mix"]
