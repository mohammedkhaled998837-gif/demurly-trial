"""How much of the claim window customers actually use."""

from __future__ import annotations

from typing import Any

from demurly.domain.bands import band_for, roll_bands
from demurly.domain.dates import days_between, parse_date
from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all

BANDS = ((0, 7, "0-7"), (8, 14, "8-14"), (15, 30, "15-30"), (31, None, "30+"))


def claim_window_usage(db: Database) -> dict[str, Any]:
    """Disputes by how many days after the clock closed they were opened.

    A window of thirty days that customers use in three is a window the desk could
    shorten; one they use in twenty-nine is a window that is doing work. The bands are
    the desk's own calendar, so the answer is about the promise rather than the dispute.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT d.id, d.opened_on, d.status, p.end_on, p.amount_cents, p.charge_kind,
               c.number AS container_number, cu.code AS customer_code,
               cu.claim_window_days AS window_days
        FROM disputes d
        JOIN charge_periods p ON p.id = d.period_id
        JOIN containers c ON c.id = p.container_id
        JOIN bookings b ON b.id = p.booking_id
        JOIN customers cu ON cu.id = b.customer_id
        ORDER BY d.opened_on, d.id
        """,
        {},
    )
    claims: list[dict[str, Any]] = []
    for row in rows:
        opened = parse_date(str(row["opened_on"]), field="opened_on")
        closed = parse_date(str(row["end_on"]), field="end_on")
        used = max(0, days_between(closed, opened))
        claims.append(
            {
                "dispute": int(row["id"]),
                "customer": row["customer_code"],
                "container": row["container_number"],
                "kind": row["charge_kind"],
                "period_end": row["end_on"],
                "opened_on": row["opened_on"],
                "days_used": used,
                "window_days": int(row["window_days"] or 0),
                "band": band_for(used, BANDS),
                "status": row["status"],
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
            }
        )
    claims.sort(key=lambda entry: -int(entry["days_used"]))
    bands = roll_bands(claims, BANDS, count_key="disputes")
    with_window = [entry for entry in claims if int(entry["window_days"]) > 0]
    used_share = (
        round(
            100.0
            * sum(int(entry["days_used"]) for entry in with_window)
            / sum(int(entry["window_days"]) for entry in with_window),
            1,
        )
        if with_window
        else 0.0
    )
    return {
        "claims": claims,
        "count": len(claims),
        "bands": bands,
        "average_days_used": round(
            sum(int(entry["days_used"]) for entry in claims) / len(claims), 1
        )
        if claims
        else 0.0,
        "window_used_share": used_share,
    }


__all__ = ["claim_window_usage"]
