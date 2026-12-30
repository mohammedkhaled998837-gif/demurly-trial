"""Tariffs whose free time is out of line with the rest of the book."""

from __future__ import annotations

from statistics import median
from typing import Any

from demurly.store.db import Database
from demurly.store.query import fetch_all


def free_day_spread(db: Database) -> dict[str, Any]:
    """Active tariffs per charge kind, with each one's free days against the median.

    Free time is the part of a tariff a customer argues about and the part the desk
    gives away without noticing. A carrier priced at twice the median free days is
    either a negotiated deal or a keying slip, and the list says which row to check
    before the next renewal.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT t.id, t.charge_kind, t.free_days, t.day_basis,
               ca.code AS carrier_code, ct.code AS type_code
        FROM tariffs t
        JOIN carriers ca ON ca.id = t.carrier_id
        JOIN container_types ct ON ct.id = t.container_type_id
        WHERE t.active = 1
        ORDER BY t.charge_kind, t.free_days DESC
        """,
        {},
    )
    by_kind: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_kind.setdefault(str(row["charge_kind"]), []).append(row)
    kinds: list[dict[str, Any]] = []
    rows_out: list[dict[str, Any]] = []
    for kind in sorted(by_kind):
        entries = by_kind[kind]
        typical = float(median(int(entry["free_days"]) for entry in entries))
        kinds.append(
            {
                "kind": kind,
                "tariffs": len(entries),
                "median_free_days": typical,
                "most_free_days": max(int(entry["free_days"]) for entry in entries),
                "least_free_days": min(int(entry["free_days"]) for entry in entries),
            }
        )
        for entry in entries:
            days = int(entry["free_days"])
            rows_out.append(
                {
                    "tariff": int(entry["id"]),
                    "carrier": entry["carrier_code"],
                    "container_type": entry["type_code"],
                    "kind": kind,
                    "free_days": days,
                    "median_free_days": typical,
                    "above_median": days - int(typical),
                    "share_above": round(100.0 * (days - typical) / typical, 1) if typical else 0.0,
                }
            )
    rows_out.sort(key=lambda entry: (-float(entry["share_above"]), str(entry["carrier"])))
    widest = [entry for entry in rows_out if float(entry["share_above"]) >= 50]
    return {
        "tariffs": rows_out,
        "count": len(rows_out),
        "kinds": kinds,
        "wide": len(widest),
    }


__all__ = ["free_day_spread"]
