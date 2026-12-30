"""The terms the book is billed on, and how much money each term carries."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all

BANDS: tuple[tuple[str, int, int | None], ...] = (
    ("on demand", 0, 0),
    ("up to 15 days", 1, 15),
    ("up to 30 days", 16, 30),
    ("up to 60 days", 31, 60),
    ("longer", 61, None),
)


def invoice_terms_mix(db: Database) -> dict[str, Any]:
    """Live billing grouped by the terms the account is on.

    Terms are the desk's own decision, so a third of the book sitting on sixty days is a
    decision somebody made once and nobody has revisited. The bands are fixed so the mix
    can be put beside last quarter's, and the count of accounts in each band says whether
    the money sits with a few long-dated customers or with many short ones.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT cu.payment_terms_days AS terms,
               count(DISTINCT cu.id) AS accounts,
               count(v.id) AS invoices,
               coalesce(sum(v.total_cents), 0) AS cents
        FROM customers cu
        LEFT JOIN invoices v ON v.customer_id = cu.id AND v.status <> 'void'
        GROUP BY cu.payment_terms_days
        ORDER BY terms
        """,
        {},
    )
    grand = sum(int(row["cents"]) for row in rows)
    bands: list[dict[str, Any]] = []
    for label, low, high in BANDS:
        picked = [
            row
            for row in rows
            if low <= int(row["terms"]) and (high is None or int(row["terms"]) <= high)
        ]
        cents = sum(int(row["cents"]) for row in picked)
        bands.append(
            {
                "band": label,
                "accounts": sum(int(row["accounts"]) for row in picked),
                "invoices": sum(int(row["invoices"]) for row in picked),
                "amount_cents": cents,
                "amount": format_cents(cents),
                "share": round(100.0 * cents / grand, 1) if grand else 0.0,
            }
        )
    return {
        "bands": bands,
        "amount_cents": grand,
        "amount": format_cents(grand),
        "accounts": sum(int(row["accounts"]) for row in rows),
    }


__all__ = ["BANDS", "invoice_terms_mix"]
