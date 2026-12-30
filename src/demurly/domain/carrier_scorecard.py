"""What each carrier costs the desk, in money and in argument.

A carrier is not a vendor the desk chooses: it is the party whose free time, whose
release speed and whose paperwork decide how much demurrage the desk can bill. The
utilisation report counts the equipment a carrier brings. This one counts the
consequences: how many days the clocks ran, how much was billed, how much of that
was given away in disputes, and how often the desk had to argue at all. A carrier
whose billed days are long and whose disputes are frequent is a carrier the desk
should price differently, not one it should chase harder.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def carrier_scorecard(db: Database, *, since: str | None = None) -> dict[str, Any]:
    """Per carrier: bookings, billable days, what was billed and what was given back.

    Only periods that were actually priced count towards the money and the days;
    a voided period was a mistake the desk corrected, and counting it would credit
    the carrier with a charge nobody ever owed.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT ca.code AS carrier,
               COUNT(DISTINCT b.id) AS bookings,
               COUNT(DISTINCT p.container_id) AS containers,
               COALESCE(SUM(CASE WHEN p.status <> 'void' THEN p.billable_days ELSE 0 END), 0)
                   AS billable_days,
               COALESCE(SUM(CASE WHEN p.status <> 'void' THEN p.amount_cents ELSE 0 END), 0)
                   AS billed_cents,
               COALESCE(SUM(CASE WHEN p.status <> 'void' THEN p.free_days ELSE 0 END), 0)
                   AS free_days,
               COUNT(CASE WHEN p.status <> 'void' THEN 1 END) AS periods
        FROM carriers ca
        LEFT JOIN bookings b ON b.carrier_id = ca.id
             AND (:since IS NULL OR b.opened_on >= :since)
        LEFT JOIN charge_periods p ON p.booking_id = b.id
        GROUP BY ca.code
        ORDER BY ca.code
        """,
        {"since": since},
    )
    disputes = _disputes(db, since=since)
    adjustments = _adjustments(db, since=since)
    carriers: list[dict[str, Any]] = []
    for row in rows:
        code = str(row["carrier"])
        billed = int(row["billed_cents"])
        dispute = disputes.get(code, {"disputes": 0, "upheld": 0, "waived_cents": 0})
        periods = int(row["periods"])
        days = int(row["billable_days"])
        carriers.append(
            {
                "carrier": code,
                "bookings": int(row["bookings"]),
                "containers": int(row["containers"]),
                "periods": periods,
                "billable_days": days,
                "average_days": round(days / periods, 1) if periods else 0.0,
                "billed_cents": billed,
                "billed": format_cents(billed),
                "free_days_granted": int(adjustments.get(code, 0)),
                "disputes": int(dispute["disputes"]),
                "upheld": int(dispute["upheld"]),
                "waived_cents": int(dispute["waived_cents"]),
                "waived": format_cents(int(dispute["waived_cents"])),
                "waived_share": _share(int(dispute["waived_cents"]), billed),
            }
        )
    carriers.sort(key=lambda row: (-int(row["billed_cents"]), str(row["carrier"])))
    total_billed = sum(int(row["billed_cents"]) for row in carriers)
    total_waived = sum(int(row["waived_cents"]) for row in carriers)
    return {
        "since": since,
        "carriers": carriers,
        "count": len(carriers),
        "billed": format_cents(total_billed),
        "billed_cents": total_billed,
        "waived": format_cents(total_waived),
        "waived_cents": total_waived,
        "disputes": sum(int(row["disputes"]) for row in carriers),
    }


def _disputes(db: Database, *, since: str | None) -> dict[str, dict[str, int]]:
    """Disputes and waivers per carrier, joined through the booking they belong to."""
    rows = fetch_all(
        db.connection,
        """
        SELECT ca.code AS carrier, COUNT(d.id) AS disputes,
               COUNT(CASE WHEN d.status = 'upheld' THEN 1 END) AS upheld,
               COALESCE(SUM(d.waiver_cents), 0) AS waived_cents
        FROM disputes d
        JOIN charge_periods p ON p.id = d.period_id
        JOIN bookings b ON b.id = p.booking_id
        JOIN carriers ca ON ca.id = b.carrier_id
        WHERE (:since IS NULL OR d.opened_on >= :since)
        GROUP BY ca.code
        """,
        {"since": since},
    )
    return {
        str(row["carrier"]): {
            "disputes": int(row["disputes"]),
            "upheld": int(row["upheld"]),
            "waived_cents": int(row["waived_cents"]),
        }
        for row in rows
    }


def _adjustments(db: Database, *, since: str | None) -> dict[str, int]:
    """Free days granted past the tariff, per carrier."""
    rows = fetch_all(
        db.connection,
        """
        SELECT ca.code AS carrier, COALESCE(SUM(f.days), 0) AS days
        FROM booking_free_days f
        JOIN bookings b ON b.id = f.booking_id
        JOIN carriers ca ON ca.id = b.carrier_id
        WHERE (:since IS NULL OR b.opened_on >= :since)
        GROUP BY ca.code
        """,
        {"since": since},
    )
    return {str(row["carrier"]): int(row["days"]) for row in rows}


def _share(part: int, whole: int) -> float:
    """A share as a percentage, zero when there was nothing to divide by."""
    return round(100.0 * part / whole, 1) if whole else 0.0


__all__ = ["carrier_scorecard"]
