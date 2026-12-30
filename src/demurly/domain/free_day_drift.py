"""The free time the desk gave away beyond what the tariff says.

Every carrier tariff sets free days. Every day granted past that is money the
desk chose not to bill, and the reason recorded at the counter is the only place
that choice is written down. One adjustment is a favour to a good customer; the
same reason thirty times in a month is a tariff that no longer matches the trade,
and nobody notices it while the adjustments live inside individual bookings.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def free_day_drift(
    db: Database,
    *,
    since: str | None = None,
    min_days: int = 1,
) -> dict[str, Any]:
    """Free days granted past the tariff, grouped by carrier, kind and reason.

    The money column is what the granted days would have earned at the booking's
    own priced day rate, so a day given away on a cheap box does not read like a
    day given away on an expensive one. A booking whose clock was never priced has
    no rate to use, and its days are counted with the money left at zero rather
    than priced from a guess.
    """
    sql = [
        """
        SELECT f.days, f.reason, f.created_by, f.created_at, f.charge_kind,
               b.code AS booking_code, ca.code AS carrier_code, cu.code AS customer_code,
               (SELECT p.amount_cents / NULLIF(p.billable_days, 0)
                  FROM charge_periods p
                 WHERE p.booking_id = b.id AND p.charge_kind = f.charge_kind
                   AND p.billable_days > 0
                 ORDER BY p.id DESC LIMIT 1) AS day_rate_cents
        FROM booking_free_days f
        JOIN bookings b ON b.id = f.booking_id
        JOIN carriers ca ON ca.id = b.carrier_id
        JOIN customers cu ON cu.id = b.customer_id
        WHERE 1 = 1
        """
    ]
    params: dict[str, Any] = {}
    if since is not None:
        sql.append("AND f.created_at >= :since")
        params["since"] = since
    sql.append("ORDER BY f.created_at DESC, f.id DESC")
    rows = fetch_all(db.connection, " ".join(sql), params)
    adjustments = [
        {
            "booking": row["booking_code"],
            "carrier": row["carrier_code"],
            "customer": row["customer_code"],
            "kind": row["charge_kind"],
            "days": int(row["days"]),
            "reason": row["reason"],
            "granted_by": row["created_by"],
            "granted_at": row["created_at"],
            "rate_cents": int(row["day_rate_cents"] or 0),
            "value_cents": int(row["days"]) * int(row["day_rate_cents"] or 0),
        }
        for row in rows
    ]
    by_carrier: dict[str, dict[str, Any]] = {}
    by_reason: dict[str, dict[str, Any]] = {}
    by_customer: dict[str, dict[str, Any]] = {}
    for row in adjustments:
        carrier = by_carrier.setdefault(
            str(row["carrier"]),
            {
                "carrier": str(row["carrier"]),
                "adjustments": 0,
                "days": 0,
                "value_cents": 0,
                "bookings": set(),
            },
        )
        carrier["adjustments"] = int(carrier["adjustments"]) + 1
        carrier["days"] = int(carrier["days"]) + int(row["days"])
        carrier["value_cents"] = int(carrier["value_cents"]) + int(row["value_cents"])
        carrier["bookings"].add(str(row["booking"]))
        account = by_customer.setdefault(
            str(row["customer"]),
            {"customer": str(row["customer"]), "adjustments": 0, "days": 0, "value_cents": 0},
        )
        account["adjustments"] = int(account["adjustments"]) + 1
        account["days"] = int(account["days"]) + int(row["days"])
        account["value_cents"] = int(account["value_cents"]) + int(row["value_cents"])
        reason = str(row["reason"]).strip().lower() or "no reason recorded"
        bucket = by_reason.setdefault(
            reason, {"reason": reason, "adjustments": 0, "days": 0, "value_cents": 0}
        )
        bucket["adjustments"] = int(bucket["adjustments"]) + 1
        bucket["days"] = int(bucket["days"]) + int(row["days"])
        bucket["value_cents"] = int(bucket["value_cents"]) + int(row["value_cents"])
    carriers = [
        {
            "carrier": bucket["carrier"],
            "adjustments": bucket["adjustments"],
            "bookings": len(bucket["bookings"]),
            "days": bucket["days"],
            "value": format_cents(int(bucket["value_cents"])),
            "value_cents": int(bucket["value_cents"]),
        }
        for bucket in by_carrier.values()
        if int(bucket["days"]) >= min_days
    ]
    carriers.sort(key=lambda row: (-int(row["days"]), -int(row["value_cents"])))
    reasons = [
        {
            "reason": bucket["reason"],
            "adjustments": bucket["adjustments"],
            "days": bucket["days"],
            "value": format_cents(int(bucket["value_cents"])),
            "value_cents": int(bucket["value_cents"]),
        }
        for bucket in by_reason.values()
    ]
    reasons.sort(key=lambda row: (-int(row["days"]), -int(row["value_cents"])))
    customers = [
        {
            "customer": bucket["customer"],
            "adjustments": bucket["adjustments"],
            "days": bucket["days"],
            "value": format_cents(int(bucket["value_cents"])),
        }
        for bucket in by_customer.values()
    ]
    customers.sort(key=lambda row: (-int(row["days"]), -int(row["adjustments"])))
    by_recorder: dict[str, dict[str, Any]] = {}
    for row in adjustments:
        who = str(row["granted_by"] or "not recorded")
        bucket = by_recorder.setdefault(
            who, {"granted_by": who, "adjustments": 0, "days": 0, "value_cents": 0}
        )
        bucket["adjustments"] = int(bucket["adjustments"]) + 1
        bucket["days"] = int(bucket["days"]) + int(row["days"])
        bucket["value_cents"] = int(bucket["value_cents"]) + int(row["value_cents"])
    recorders = [
        {
            "granted_by": bucket["granted_by"],
            "adjustments": bucket["adjustments"],
            "days": bucket["days"],
            "value": format_cents(int(bucket["value_cents"])),
            "value_cents": int(bucket["value_cents"]),
        }
        for bucket in by_recorder.values()
    ]
    recorders.sort(key=lambda row: (-int(row["days"]), str(row["granted_by"])))
    by_month: dict[str, dict[str, Any]] = {}
    for row in adjustments:
        month = str(row["granted_at"])[:7]
        bucket = by_month.setdefault(
            month, {"month": month, "adjustments": 0, "days": 0, "value_cents": 0}
        )
        bucket["adjustments"] = int(bucket["adjustments"]) + 1
        bucket["days"] = int(bucket["days"]) + int(row["days"])
        bucket["value_cents"] = int(bucket["value_cents"]) + int(row["value_cents"])
    months = [
        {
            "month": bucket["month"],
            "adjustments": bucket["adjustments"],
            "days": bucket["days"],
            "value": format_cents(int(bucket["value_cents"])),
            "value_cents": int(bucket["value_cents"]),
        }
        for bucket in sorted(by_month.values(), key=lambda item: str(item["month"]))
    ]
    granted = sum(int(row["days"]) for row in adjustments)
    value = sum(int(row["value_cents"]) for row in adjustments)
    return {
        "since": since,
        "min_days": min_days,
        "adjustments": adjustments,
        "count": len(adjustments),
        "days": granted,
        "value": format_cents(value),
        "value_cents": value,
        "by_carrier": carriers,
        "by_reason": reasons,
        "by_customer": customers,
        "by_month": months,
        "by_recorder": recorders,
    }


__all__ = ["free_day_drift"]
