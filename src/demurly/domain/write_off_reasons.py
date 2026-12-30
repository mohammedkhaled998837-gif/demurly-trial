"""The reasons balances were given up, and what each one cost."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def write_off_reasons(db: Database) -> dict[str, Any]:
    """Write-offs grouped by the reason on the record, reversed ones left out.

    A reason that keeps coming back is a customer the desk should stop selling to or
    a charge it should stop raising. Reversed write-offs are dropped from the money
    because a withdrawal puts the balance back, and counting both would report the
    same pounds twice.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT reason,
               count(*) AS write_offs,
               count(DISTINCT invoice_id) AS invoices,
               sum(amount_cents) AS cents
        FROM write_offs
        WHERE reversed_on IS NULL
        GROUP BY reason
        ORDER BY cents DESC, write_offs DESC, reason
        """,
        {},
    )
    total = sum(int(row["cents"]) for row in rows)
    reasons: list[dict[str, Any]] = []
    for row in rows:
        cents = int(row["cents"])
        count = int(row["write_offs"])
        reasons.append(
            {
                "reason": row["reason"],
                "write_offs": count,
                "invoices": int(row["invoices"]),
                "amount_cents": cents,
                "amount": format_cents(cents),
                "average": format_cents(round(cents / count)) if count else format_cents(0),
                "share": round(100.0 * cents / total, 1) if total else 0.0,
            }
        )
    return {
        "reasons": reasons,
        "count": len(reasons),
        "write_offs": sum(int(row["write_offs"]) for row in reasons),
        "amount_cents": total,
        "amount": format_cents(total),
    }


__all__ = ["write_off_reasons"]
