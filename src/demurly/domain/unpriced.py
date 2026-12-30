"""Finished cycles nobody priced, and boxes nobody has moved in weeks.

Two quiet ways the desk loses money. The first is a cycle that finished and was
never priced: the moves are all there, the empty return is recorded, and no charge
period was ever computed, so the work is done and no invoice will ever cover it.
The second is the opposite: a box that is still out and has not moved for weeks,
which is either a customer holding equipment or a gatehouse that stopped recording
moves. Both are invisible in the totals, because neither produces a number.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, format_date, parse_date
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database
from demurly.store.query import fetch_all


def unpriced(
    db: Database,
    *,
    as_of: str,
    stale_days: int = 30,
    customer_code: str | None = None,
) -> dict[str, Any]:
    """Cycles that finished without a charge, and boxes that have stopped moving.

    A finished cycle is unpriced when the empty return is recorded and there is no
    charge period for a kind the cycle should have produced. A box is stale when its
    last move is older than the window and the booking is still open: the clock is
    running, so the days are not lost yet, but nobody has looked at it.
    """
    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    rows = fetch_all(
        db.connection,
        """
        SELECT b.code AS booking_code, b.status AS booking_status, cu.code AS customer_code,
               ca.code AS carrier_code, c.number AS container_number, c.status AS container_status,
               (SELECT MIN(m.occurred_on) FROM moves m
                 WHERE m.booking_id = b.id AND m.container_id = c.id
                   AND m.kind = 'discharge') AS discharged_on,
               (SELECT MAX(m.occurred_on) FROM moves m
                 WHERE m.booking_id = b.id AND m.container_id = c.id
                   AND m.kind = 'empty_return') AS returned_on,
               (SELECT MAX(m.occurred_on) FROM moves m
                 WHERE m.booking_id = b.id AND m.container_id = c.id) AS last_move_on,
               (SELECT GROUP_CONCAT(DISTINCT p.charge_kind) FROM charge_periods p
                 WHERE p.booking_id = b.id AND p.container_id = c.id
                   AND p.status <> 'void') AS priced_kinds
        FROM bookings b
        JOIN customers cu ON cu.id = b.customer_id
        JOIN carriers ca ON ca.id = b.carrier_id
        JOIN moves m ON m.booking_id = b.id
        JOIN containers c ON c.id = m.container_id
        GROUP BY b.id, c.id
        """,
        {},
    )
    finished: list[dict[str, Any]] = []
    stale: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        code = str(row["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        key = (str(row["booking_code"]), str(row["container_number"]))
        if key in seen:
            continue
        seen.add(key)
        priced = {kind for kind in str(row["priced_kinds"] or "").split(",") if kind.strip()}
        returned = row["returned_on"]
        if returned is not None:
            missing = [
                kind.value
                for kind in (ChargeKind.DEMURRAGE, ChargeKind.DETENTION)
                if kind.value not in priced
            ]
            if missing:
                finished.append(
                    {
                        "booking": key[0],
                        "container": key[1],
                        "customer": code,
                        "carrier": row["carrier_code"],
                        "returned_on": returned,
                        "days_since": days_between(
                            parse_date(str(returned), field="returned_on"), day
                        ),
                        "missing_kinds": missing,
                    }
                )
            continue
        if str(row["booking_status"]) != "open":
            continue
        last = row["last_move_on"]
        if last is None:
            continue
        quiet = days_between(parse_date(str(last), field="last_move_on"), day)
        if quiet < stale_days:
            continue
        stale.append(
            {
                "booking": key[0],
                "container": key[1],
                "customer": code,
                "carrier": row["carrier_code"],
                "last_move_on": last,
                "days_quiet": quiet,
                "discharged_on": row["discharged_on"],
            }
        )
    by_carrier: dict[str, dict[str, Any]] = {}
    for row in finished:
        bucket = by_carrier.setdefault(
            str(row["carrier"]), {"carrier": str(row["carrier"]), "unpriced": 0, "oldest_days": 0}
        )
        bucket["unpriced"] = int(bucket["unpriced"]) + 1
        bucket["oldest_days"] = max(int(bucket["oldest_days"]), int(row["days_since"]))
    for row in stale:
        bucket = by_carrier.setdefault(
            str(row["carrier"]), {"carrier": str(row["carrier"]), "unpriced": 0, "oldest_days": 0}
        )
        bucket["oldest_days"] = max(int(bucket["oldest_days"]), int(row["days_quiet"]))
    carriers = [
        {
            "carrier": bucket["carrier"],
            "unpriced": bucket["unpriced"],
            "oldest_days": bucket["oldest_days"],
        }
        for bucket in by_carrier.values()
    ]
    carriers.sort(key=lambda row: (-int(row["unpriced"]), -int(row["oldest_days"])))
    by_month: dict[str, dict[str, Any]] = {}
    for row in finished:
        month = str(row["returned_on"])[:7]
        bucket = by_month.setdefault(month, {"month": month, "unpriced": 0})
        bucket["unpriced"] = int(bucket["unpriced"]) + 1
    months = [
        {"month": bucket["month"], "unpriced": bucket["unpriced"]}
        for bucket in sorted(by_month.values(), key=lambda item: str(item["month"]))
    ]
    finished.sort(key=lambda row: (-int(row["days_since"]), str(row["booking"])))
    stale.sort(key=lambda row: (-int(row["days_quiet"]), str(row["booking"])))
    return {
        "as_of": format_date(day),
        "customer": wanted,
        "stale_days": stale_days,
        "unpriced": finished,
        "unpriced_count": len(finished),
        "stale": stale,
        "stale_count": len(stale),
        "oldest_unpriced_days": max((int(row["days_since"]) for row in finished), default=0),
        "oldest_stale_days": max((int(row["days_quiet"]) for row in stale), default=0),
        "by_carrier": carriers,
        "by_month": months,
    }


__all__ = ["unpriced"]
