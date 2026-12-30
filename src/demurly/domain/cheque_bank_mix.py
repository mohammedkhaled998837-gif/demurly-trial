"""Which banks the paper comes from, and which of it bounces."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def cheque_bank_mix(db: Database) -> dict[str, Any]:
    """Cheques grouped by the bank written on them, with what became of each.

    A bank whose paper bounces more often than the rest is worth knowing before the
    drawer takes another cheque from it. A cheque with no bank written on it is its
    own line rather than a silent share of the total, because nobody can chase a
    bank that was never recorded.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT CASE WHEN trim(bank) = '' THEN 'not recorded' ELSE bank END AS bank,
               count(*) AS cheques,
               sum(CASE WHEN status = 'held' THEN 1 ELSE 0 END) AS held,
               sum(CASE WHEN status = 'cleared' THEN 1 ELSE 0 END) AS cleared,
               sum(CASE WHEN status = 'bounced' THEN 1 ELSE 0 END) AS bounced,
               sum(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled,
               sum(amount_cents) AS cents
        FROM cheques
        GROUP BY bank
        ORDER BY cheques DESC, bank
        """,
        {},
    )
    banks: list[dict[str, Any]] = []
    for row in rows:
        cheques = int(row["cheques"])
        bounced = int(row["bounced"])
        settled = int(row["cleared"]) + bounced
        banks.append(
            {
                "bank": row["bank"],
                "cheques": cheques,
                "held": int(row["held"]),
                "cleared": int(row["cleared"]),
                "bounced": bounced,
                "cancelled": int(row["cancelled"]),
                "bounce_share": round(100.0 * bounced / settled, 1) if settled else 0.0,
                "amount_cents": int(row["cents"]),
                "amount": format_cents(int(row["cents"])),
            }
        )
    return {
        "banks": banks,
        "count": len(banks),
        "cheques": sum(int(row["cheques"]) for row in banks),
        "amount_cents": sum(int(row["amount_cents"]) for row in banks),
        "amount": format_cents(sum(int(row["amount_cents"]) for row in banks)),
    }


__all__ = ["cheque_bank_mix"]
