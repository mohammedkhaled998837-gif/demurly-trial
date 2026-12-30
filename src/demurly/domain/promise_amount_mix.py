"""Promises read by the money each one was for."""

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


def promise_amount_mix(db: Database) -> dict[str, Any]:
    """Promises banded by the money each was for, with how many of each held.

    A small promise is a customer buying a week and a large one is a customer buying a
    quarter, and the share that holds is usually not the same for both. Voided bills are
    left out, because a promise against a bill that no longer exists cannot be kept.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT p.amount_cents,
               p.kept_on,
               p.broken_on
        FROM payment_promises p
        JOIN invoices v ON v.id = p.invoice_id
        WHERE v.status <> 'void'
        """,
        {},
    )
    entries = [
        (int(row["amount_cents"]), row["kept_on"] is not None, row["broken_on"] is not None)
        for row in rows
    ]
    grand = sum(cents for cents, _, _ in entries)
    bands: list[dict[str, Any]] = []
    for label, low, high in BANDS:
        picked = [e for e in entries if e[0] >= low and (high is None or e[0] <= high)]
        cents = sum(e[0] for e in picked)
        kept = sum(1 for e in picked if e[1])
        broken = sum(1 for e in picked if e[2])
        settled = kept + broken
        bands.append(
            {
                "band": label,
                "promises": len(picked),
                "amount_cents": cents,
                "amount": format_cents(cents),
                "kept_share": round(100.0 * kept / settled, 1) if settled else 0.0,
                "share": round(100.0 * cents / grand, 1) if grand else 0.0,
            }
        )
    return {
        "bands": bands,
        "promises": len(entries),
        "amount_cents": grand,
        "amount": format_cents(grand),
        "kept": sum(1 for e in entries if e[1]),
        "broken": sum(1 for e in entries if e[2]),
    }


__all__ = ["BANDS", "promise_amount_mix"]
