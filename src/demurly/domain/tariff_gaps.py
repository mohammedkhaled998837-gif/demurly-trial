"""Clock combinations in use that have no tariff to price them."""

from __future__ import annotations

from typing import Any

from demurly.specs.enums import ChargeKind
from demurly.store.db import Database
from demurly.store.query import fetch_all


def tariff_gaps(db: Database) -> dict[str, Any]:
    """Carrier and box combinations on live bookings with no active tariff.

    A tariff is what turns a closed clock into money, so a combination without one
    is work the desk cannot bill: the clock runs, the free days pass, and the bill
    stops at the pricing step. The report names the combination and the bookings
    waiting behind it, because the fix is one tariff row rather than an argument.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT DISTINCT b.carrier_id, c.type_id, ca.code AS carrier_code,
               ct.code AS type_code, b.code AS booking_code, cu.code AS customer_code
        FROM bookings b
        JOIN carriers ca ON ca.id = b.carrier_id
        JOIN containers c ON c.carrier_id = b.carrier_id
        JOIN container_types ct ON ct.id = c.type_id
        JOIN customers cu ON cu.id = b.customer_id
        WHERE b.status <> 'closed'
        ORDER BY ca.code, ct.code, b.code
        """,
        {},
    )
    priced = {
        (int(row["carrier_id"]), int(row["container_type_id"]), str(row["charge_kind"]))
        for row in fetch_all(
            db.connection,
            """
            SELECT carrier_id, container_type_id, charge_kind
            FROM tariffs
            WHERE active = 1
            """,
            {},
        )
    }
    gaps: dict[tuple[int, int, str], dict[str, Any]] = {}
    for row in rows:
        carrier_id = int(row["carrier_id"])
        type_id = int(row["type_id"])
        for kind in ChargeKind:
            if (carrier_id, type_id, kind.value) in priced:
                continue
            key = (carrier_id, type_id, kind.value)
            entry = gaps.setdefault(
                key,
                {
                    "carrier": row["carrier_code"],
                    "container_type": row["type_code"],
                    "kind": kind.value,
                    "bookings": [],
                    "customers": set(),
                },
            )
            bookings = entry["bookings"]
            if row["booking_code"] not in bookings:
                bookings.append(str(row["booking_code"]))
            customers = entry["customers"]
            customers.add(str(row["customer_code"]))
    missing = [
        {
            "carrier": entry["carrier"],
            "container_type": entry["container_type"],
            "kind": entry["kind"],
            "bookings": len(entry["bookings"]),
            "customers": len(entry["customers"]),
            "booking_codes": sorted(entry["bookings"])[:10],
        }
        for entry in gaps.values()
    ]
    missing.sort(key=lambda row: (-int(row["bookings"]), str(row["carrier"]), str(row["kind"])))
    return {
        "gaps": missing,
        "count": len(missing),
        "bookings": sum(int(row["bookings"]) for row in missing),
        "carriers": len({row["carrier"] for row in missing}),
    }


__all__ = ["tariff_gaps"]
