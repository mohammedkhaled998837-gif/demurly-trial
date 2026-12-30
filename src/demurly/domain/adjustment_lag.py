"""How late a mistake is corrected, measured from the bill it was on."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def adjustment_lag(db: Database) -> dict[str, Any]:
    """Credit notes by the days between the invoice and the note that corrects it.

    A note raised the day the bill goes out is a keying slip somebody caught; one raised
    a month later is a customer who argued and won. The bands say which of the two the
    desk is doing, and reversed notes are left out because a withdrawn correction is not
    a correction any more.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT v.number AS invoice, cu.code AS customer,
               CAST(julianday(n.issued_on) - julianday(v.issued_on) AS INTEGER) AS lag_days,
               n.amount_cents, n.reason
        FROM credit_notes n
        JOIN invoices v ON v.id = n.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE n.reversed_on IS NULL
        ORDER BY lag_days DESC, v.number
        """,
        {},
    )
    lags = [int(row["lag_days"]) for row in rows]
    notes: list[dict[str, Any]] = []
    for row in rows:
        notes.append(
            {
                "invoice": row["invoice"],
                "customer": row["customer"],
                "lag_days": int(row["lag_days"]),
                "amount": format_cents(int(row["amount_cents"])),
                "reason": row["reason"],
            }
        )
    total = sum(int(row["amount_cents"]) for row in rows)
    return {
        "notes": notes,
        "count": len(notes),
        "same_day": sum(1 for lag in lags if lag <= 0),
        "within_a_week": sum(1 for lag in lags if 1 <= lag <= 7),
        "later": sum(1 for lag in lags if lag > 7),
        "average_days": round(sum(lags) / len(lags), 1) if lags else 0.0,
        "amount_cents": total,
        "amount": format_cents(total),
    }


__all__ = ["adjustment_lag"]
