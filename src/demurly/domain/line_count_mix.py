"""How many lines a bill carries, and where the money sits."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all

BANDS: tuple[tuple[str, int, int | None], ...] = (
    ("one line", 1, 1),
    ("two or three", 2, 3),
    ("four to six", 4, 6),
    ("seven or more", 7, None),
)


def line_count_mix(db: Database) -> dict[str, Any]:
    """Live invoices banded by how many lines they carry, with the money in each band.

    A book of one-line bills is a book the desk raises from a clock and sends; a book of
    long bills is one somebody assembles by hand and argues about. The bands are fixed
    so two months can be put side by side, and a bill with no lines is counted in its
    own place rather than dropped, because an empty bill is a mistake worth seeing.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT v.id, v.total_cents, count(l.id) AS lines
        FROM invoices v
        LEFT JOIN invoice_lines l ON l.invoice_id = v.id
        WHERE v.status <> 'void'
        GROUP BY v.id
        """,
        {},
    )
    counted = [(int(row["lines"]), int(row["total_cents"])) for row in rows]
    grand = sum(cents for _, cents in counted)
    bands: list[dict[str, Any]] = []
    for label, low, high in BANDS:
        picked = [
            cents for lines, cents in counted if lines >= low and (high is None or lines <= high)
        ]
        cents = sum(picked)
        bands.append(
            {
                "band": label,
                "invoices": len(picked),
                "amount_cents": cents,
                "amount": format_cents(cents),
                "share": round(100.0 * cents / grand, 1) if grand else 0.0,
            }
        )
    empty = [cents for lines, cents in counted if lines == 0]
    return {
        "bands": bands,
        "invoices": len(counted),
        "amount_cents": grand,
        "amount": format_cents(grand),
        "empty_bills": len(empty),
        "average_lines": round(sum(lines for lines, _ in counted) / len(counted), 1)
        if counted
        else 0.0,
    }


__all__ = ["BANDS", "line_count_mix"]
