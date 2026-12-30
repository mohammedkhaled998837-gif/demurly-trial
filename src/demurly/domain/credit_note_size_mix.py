"""How big the corrections are."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all

BANDS: tuple[tuple[str, int, int | None], ...] = (
    ("under 10", 0, 999),
    ("10 to 99", 1000, 9999),
    ("100 to 499", 10000, 49999),
    ("500 and up", 50000, None),
)


def credit_note_size_mix(db: Database) -> dict[str, Any]:
    """Credit notes counted in size bands, with the money each band carries.

    A book of small notes is a desk keying rates wrong by a pound and catching it; a book
    of large ones is a desk arguing about free days and losing. The bands are fixed so a
    quarter can be put beside the last one, and reversed notes are left out because a
    withdrawn correction never took anything off a bill.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT amount_cents FROM credit_notes WHERE reversed_on IS NULL
        """,
        {},
    )
    amounts = [int(row["amount_cents"]) for row in rows]
    grand = sum(amounts)
    bands: list[dict[str, Any]] = []
    for label, low, high in BANDS:
        picked = [value for value in amounts if value >= low and (high is None or value <= high)]
        cents = sum(picked)
        bands.append(
            {
                "band": label,
                "notes": len(picked),
                "amount_cents": cents,
                "amount": format_cents(cents),
                "share": round(100.0 * cents / grand, 1) if grand else 0.0,
            }
        )
    return {
        "bands": bands,
        "notes": len(amounts),
        "amount_cents": grand,
        "amount": format_cents(grand),
        "average": format_cents(round(grand / len(amounts))) if amounts else format_cents(0),
    }


__all__ = ["BANDS", "credit_note_size_mix"]
