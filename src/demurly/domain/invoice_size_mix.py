"""The book read by the size of its bills."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all

BANDS: tuple[tuple[str, int, int | None], ...] = (
    ("under 100", 0, 9999),
    ("100 to 499", 10000, 49999),
    ("500 to 999", 50000, 99999),
    ("1000 and up", 100000, None),
)


def invoice_size_mix(db: Database) -> dict[str, Any]:
    """Live invoices counted in size bands, with the money each band carries.

    A book of many small bills and a book of a few large ones need different desks:
    the first is a volume of keying, the second is a handful of arguments worth a
    manager's time. The bands are fixed so two months can be put side by side.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT total_cents FROM invoices WHERE status <> 'void'
        """,
        {},
    )
    totals = [int(row["total_cents"]) for row in rows]
    grand = sum(totals)
    bands: list[dict[str, Any]] = []
    for label, low, high in BANDS:
        picked = [c for c in totals if c >= low and (high is None or c <= high)]
        cents = sum(picked)
        bands.append(
            {
                "band": label,
                "invoices": len(picked),
                "amount_cents": cents,
                "amount": format_cents(cents),
                "share": round(100.0 * cents / grand, 1) if grand else 0.0,
                "average": format_cents(round(cents / len(picked))) if picked else format_cents(0),
            }
        )
    return {
        "bands": bands,
        "invoices": len(totals),
        "amount_cents": grand,
        "amount": format_cents(grand),
        "average": format_cents(round(grand / len(totals))) if totals else format_cents(0),
    }


__all__ = ["BANDS", "invoice_size_mix"]
