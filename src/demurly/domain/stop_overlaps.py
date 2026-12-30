"""Stops that sit on top of each other: free days granted twice for one wait."""

from __future__ import annotations

from itertools import pairwise
from typing import Any

from demurly.domain.dates import days_between, parse_date
from demurly.store.db import Database
from demurly.store.query import fetch_all


def stop_overlaps(db: Database) -> dict[str, Any]:
    """Pairs of stops on the same clock whose days run into each other.

    Two stops over the same wait are one wait billed as two, and every day counted
    twice is a day the clock was not running. The report names the pair and the
    days the later stop takes from the earlier one, because the fix is to shorten
    one of them rather than to argue about the reason on either.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT s.id, s.charge_kind, s.start_on, s.end_on, s.reason, s.created_by,
               c.number AS container_number, b.code AS booking_code,
               cu.code AS customer_code
        FROM clock_stops s
        JOIN containers c ON c.id = s.container_id
        JOIN bookings b ON b.id = s.booking_id
        JOIN customers cu ON cu.id = b.customer_id
        ORDER BY s.container_id, s.booking_id, s.charge_kind, s.start_on, s.id
        """,
        {},
    )
    clocks: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for row in rows:
        key = (str(row["container_number"]), str(row["booking_code"]), str(row["charge_kind"]))
        clocks.setdefault(key, []).append(row)
    overlaps: list[dict[str, Any]] = []
    for (container, booking, kind), stops in clocks.items():
        for earlier, later in pairwise(stops):
            earlier_end = parse_date(str(earlier["end_on"]), field="end_on")
            later_start = parse_date(str(later["start_on"]), field="start_on")
            shared = days_between(later_start, earlier_end)
            if shared < 0:
                continue
            overlaps.append(
                {
                    "container": container,
                    "booking": booking,
                    "kind": kind,
                    "customer": earlier["customer_code"],
                    "first_stop": int(earlier["id"]),
                    "second_stop": int(later["id"]),
                    "first_reason": earlier["reason"],
                    "second_reason": later["reason"],
                    "first_span": f"{earlier['start_on']}..{earlier['end_on']}",
                    "second_span": f"{later['start_on']}..{later['end_on']}",
                    "shared_days": shared + 1,
                }
            )
    overlaps.sort(key=lambda row: (-int(row["shared_days"]), str(row["container"])))
    return {
        "overlaps": overlaps,
        "count": len(overlaps),
        "days": sum(int(row["shared_days"]) for row in overlaps),
        "clocks": len({(row["container"], row["booking"], row["kind"]) for row in overlaps}),
    }


__all__ = ["stop_overlaps"]
