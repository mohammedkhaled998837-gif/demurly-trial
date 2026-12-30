"""Which tariffs actually price the book."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def tariff_usage(db: Database) -> dict[str, Any]:
    """Charge periods grouped by the tariff that priced them.

    A tariff nobody prices against is a row somebody keeps maintaining for nothing, and
    a tariff carrying most of the money is one a single keying slip can move the whole
    book with. Both are worth seeing before the next rate review.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT coalesce(c.code, 'no carrier') AS carrier,
               coalesce(ct.code, 'no type') AS container_type,
               p.charge_kind,
               count(*) AS periods,
               coalesce(sum(p.billable_days), 0) AS billable_days,
               coalesce(sum(p.amount_cents), 0) AS cents
        FROM charge_periods p
        LEFT JOIN tariffs t ON t.id = p.tariff_id
        LEFT JOIN carriers c ON c.id = t.carrier_id
        LEFT JOIN container_types ct ON ct.id = t.container_type_id
        WHERE p.status <> 'void'
        GROUP BY carrier, container_type, p.charge_kind
        ORDER BY cents DESC, carrier, container_type, p.charge_kind
        """,
        {},
    )
    grand = sum(int(row["cents"]) for row in rows)
    tariffs: list[dict[str, Any]] = []
    for row in rows:
        cents = int(row["cents"])
        periods = int(row["periods"])
        tariffs.append(
            {
                "tariff": f"{row['carrier']} {row['container_type']} {row['charge_kind']}",
                "periods": periods,
                "billable_days": int(row["billable_days"]),
                "amount_cents": cents,
                "amount": format_cents(cents),
                "share": round(100.0 * cents / grand, 1) if grand else 0.0,
                "average": format_cents(round(cents / periods)) if periods else format_cents(0),
            }
        )
    return {
        "tariffs": tariffs,
        "count": len(tariffs),
        "periods": sum(int(row["periods"]) for row in tariffs),
        "amount_cents": grand,
        "amount": format_cents(grand),
    }


__all__ = ["tariff_usage"]
