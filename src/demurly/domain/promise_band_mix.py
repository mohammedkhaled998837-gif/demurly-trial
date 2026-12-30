"""Broken promises by the band of how late the money was promised for."""

from __future__ import annotations

from typing import Any

from demurly.domain.bands import band_for, roll_bands
from demurly.domain.dates import days_between, parse_date
from demurly.domain.money import format_cents
from demurly.domain.rollups import by_month
from demurly.store.db import Database
from demurly.store.query import fetch_all

BANDS = ((0, 0, "on the day"), (1, 7, "1-7 days"), (8, 30, "8-30 days"), (31, None, "30+ days"))


def broken_band_mix(db: Database) -> dict[str, Any]:
    """Broken promises by how long the customer had asked for, and by month.

    The bands say what kind of promise the desk accepts: one taken for the day itself
    is a customer who meant it, and one taken a month out is a customer the desk was
    already carrying. The month view says whether that mix is getting worse.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT p.id, p.promised_on, p.created_at, p.broken_on, p.amount_cents,
               v.number AS invoice_number, cu.code AS customer_code
        FROM payment_promises p
        JOIN invoices v ON v.id = p.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE p.broken_on IS NOT NULL AND v.status <> 'void'
        ORDER BY p.broken_on DESC, p.id DESC
        """,
        {},
    )
    breaks: list[dict[str, Any]] = []
    for row in rows:
        taken = parse_date(str(row["created_at"])[:10], field="created_at")
        promised = parse_date(str(row["promised_on"]), field="promised_on")
        asked = max(0, days_between(taken, promised))
        breaks.append(
            {
                "promise": int(row["id"]),
                "invoice": row["invoice_number"],
                "customer": row["customer_code"],
                "promised_on": row["promised_on"],
                "broken_on": row["broken_on"],
                "days_asked": asked,
                "band": band_for(asked, BANDS),
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
            }
        )
    bands = roll_bands(breaks, BANDS, count_key="promises")
    months = by_month(breaks, date_key="broken_on", count_key="promises")
    longest = max((int(entry["days_asked"]) for entry in breaks), default=0)
    total = sum(int(entry["amount_cents"]) for entry in breaks)
    return {
        "breaks": breaks,
        "count": len(breaks),
        "amount_cents": total,
        "amount": format_cents(total),
        "longest_days": longest,
        "bands": bands,
        "by_month": months,
    }


__all__ = ["broken_band_mix"]
