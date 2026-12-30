"""The money that arrives, read by the size of each receipt."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all

BANDS: tuple[tuple[str, int, int | None], ...] = (
    ("under 100", 0, 9999),
    ("100 to 999", 10000, 99999),
    ("1000 to 9999", 100000, 999999),
    ("10000 and up", 1000000, None),
)


def payment_size_mix(db: Database) -> dict[str, Any]:
    """Receipts counted in size bands, with the money each band carries.

    A book that arrives in many small receipts is one the cashier keys all day; a book
    that arrives in a few large ones is one a single late transfer can hollow out. The
    bands are fixed so one month can be put against the next, and reversed receipts are
    left out because a withdrawal is not money that arrived.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT p.amount_cents
        FROM payments p
        LEFT JOIN payment_reversals r ON r.payment_id = p.id
        WHERE r.id IS NULL
        """,
        {},
    )
    amounts = [int(row["amount_cents"]) for row in rows]
    grand = sum(amounts)
    bands: list[dict[str, Any]] = []
    for label, low, high in BANDS:
        picked = [c for c in amounts if c >= low and (high is None or c <= high)]
        cents = sum(picked)
        bands.append(
            {
                "band": label,
                "receipts": len(picked),
                "amount_cents": cents,
                "amount": format_cents(cents),
                "share": round(100.0 * cents / grand, 1) if grand else 0.0,
                "average": format_cents(round(cents / len(picked))) if picked else format_cents(0),
            }
        )
    return {
        "bands": bands,
        "receipts": len(amounts),
        "amount_cents": grand,
        "amount": format_cents(grand),
        "average": format_cents(round(grand / len(amounts))) if amounts else format_cents(0),
    }


__all__ = ["BANDS", "payment_size_mix"]
