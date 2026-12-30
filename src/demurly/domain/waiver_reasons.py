"""The reasons the desk gave money away, and how much each one cost."""

from __future__ import annotations

from demurly.domain.money import format_cents
from demurly.domain.report_types import WaiverReasonReport, WaiverReasonRow
from demurly.store.db import Database
from demurly.store.query import fetch_all


def waiver_reasons(db: Database) -> WaiverReasonReport:
    """Goodwill waivers grouped by the reason written on them.

    A waiver is money given up before anybody argued, so the reasons are the desk's
    own account of why it happened. One reason carrying most of the money is a rate
    or a rule that needs changing, not a customer that needs chasing.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT reason,
               count(*) AS waivers,
               sum(amount_cents) AS cents,
               count(DISTINCT period_id) AS periods
        FROM period_waivers
        GROUP BY reason
        ORDER BY cents DESC, waivers DESC, reason
        """,
        {},
    )
    total = sum(int(row["cents"]) for row in rows)
    reasons: list[WaiverReasonRow] = []
    for row in rows:
        cents = int(row["cents"])
        count = int(row["waivers"])
        reasons.append(
            {
                "reason": row["reason"],
                "waivers": count,
                "periods": int(row["periods"]),
                "amount_cents": cents,
                "amount": format_cents(cents),
                "average": format_cents(round(cents / count)) if count else format_cents(0),
                "share": round(100.0 * cents / total, 1) if total else 0.0,
            }
        )
    return {
        "reasons": reasons,
        "count": len(reasons),
        "waivers": sum(int(row["waivers"]) for row in reasons),
        "amount_cents": total,
        "amount": format_cents(total),
    }


__all__ = ["waiver_reasons"]
