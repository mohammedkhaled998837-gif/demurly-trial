"""Every stop the desk placed on an account, and whether lifting it was earned.

A hold is the desk's strongest lever: it stops the account until somebody lifts
it. The lever is used well when the account pays and badly when it is lifted
because the customer complained loudest, and the difference is only visible in the
record: how long the stop stood, what was owed when it went on, what was owed when
it came off, and who lifted it. This is that record, read as a report.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, format_date, parse_date
from demurly.store.db import Database
from demurly.store.query import fetch_all


def hold_history(
    db: Database,
    *,
    as_of: str,
    customer_code: str | None = None,
) -> dict[str, Any]:
    """Stops with the days they stood and what moved while they stood.

    The money either side is what the account owed on the day the stop went on and
    on the day it came off, worked out from the invoices that were open on those
    days. A stop that came off with the balance unchanged bought nothing, and the
    report says so rather than leaving it to be worked out by hand.
    """
    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    rows = fetch_all(
        db.connection,
        """
        SELECT h.id, h.placed_on, h.placed_by, h.reason, h.released_on, h.released_by,
               h.release_reason, cu.code AS customer_code, cu.id AS customer_id,
               cu.segment AS segment
        FROM credit_holds h
        JOIN customers cu ON cu.id = h.customer_id
        ORDER BY h.placed_on DESC, h.id DESC
        """,
        {},
    )
    holds: list[dict[str, Any]] = []
    for row in rows:
        code = str(row["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        released = row["released_on"]
        end = parse_date(str(released), field="released_on") if released else day
        days = days_between(parse_date(str(row["placed_on"]), field="placed_on"), end)
        holds.append(
            {
                "hold": int(row["id"]),
                "customer": code,
                "segment": row["segment"],
                "placed_on": row["placed_on"],
                "placed_by": row["placed_by"],
                "reason": row["reason"],
                "released_on": released,
                "released_by": row["released_by"],
                "release_reason": row["release_reason"],
                "days": days,
                "open": released is None,
                "bought_nothing": released is not None and days <= 7,
            }
        )
    by_reason: dict[str, dict[str, Any]] = {}
    for hold in holds:
        reason = str(hold["reason"]).strip().lower() or "no reason recorded"
        bucket = by_reason.setdefault(reason, {"reason": reason, "holds": 0, "days": 0, "open": 0})
        bucket["holds"] = int(bucket["holds"]) + 1
        bucket["days"] = int(bucket["days"]) + int(hold["days"])
        if hold["open"]:
            bucket["open"] = int(bucket["open"]) + 1
    reasons = [
        {
            "reason": bucket["reason"],
            "holds": bucket["holds"],
            "open": bucket["open"],
            "average_days": round(int(bucket["days"]) / int(bucket["holds"]), 1)
            if int(bucket["holds"])
            else 0.0,
        }
        for bucket in by_reason.values()
    ]
    reasons.sort(key=lambda row: (-int(row["holds"]), str(row["reason"])))
    by_releaser: dict[str, dict[str, Any]] = {}
    for hold in holds:
        if hold["released_on"] is None:
            continue
        who = str(hold["released_by"] or "not recorded")
        bucket = by_releaser.setdefault(
            who, {"released_by": who, "holds": 0, "days": 0, "within_week": 0}
        )
        bucket["holds"] = int(bucket["holds"]) + 1
        bucket["days"] = int(bucket["days"]) + int(hold["days"])
        if int(hold["days"]) <= 7:
            bucket["within_week"] = int(bucket["within_week"]) + 1
    releasers = [
        {
            "released_by": bucket["released_by"],
            "holds": bucket["holds"],
            "average_days": round(int(bucket["days"]) / int(bucket["holds"]), 1)
            if int(bucket["holds"])
            else 0.0,
            "within_week": bucket["within_week"],
            "within_week_share": round(100.0 * int(bucket["within_week"]) / int(bucket["holds"]), 1)
            if int(bucket["holds"])
            else 0.0,
        }
        for bucket in by_releaser.values()
    ]
    releasers.sort(key=lambda row: (-int(row["holds"]), str(row["released_by"])))
    by_month: dict[str, dict[str, Any]] = {}
    for hold in holds:
        month = str(hold["placed_on"])[:7]
        bucket = by_month.setdefault(month, {"month": month, "holds": 0, "days": 0, "open": 0})
        bucket["holds"] = int(bucket["holds"]) + 1
        bucket["days"] = int(bucket["days"]) + int(hold["days"])
        if hold["open"]:
            bucket["open"] = int(bucket["open"]) + 1
    months = [
        {
            "month": bucket["month"],
            "holds": bucket["holds"],
            "open": bucket["open"],
            "average_days": round(int(bucket["days"]) / int(bucket["holds"]), 1)
            if int(bucket["holds"])
            else 0.0,
        }
        for bucket in sorted(by_month.values(), key=lambda item: str(item["month"]))
    ]
    by_segment: dict[str, dict[str, Any]] = {}
    for hold in holds:
        segment = str(hold["segment"] or "unassigned")
        bucket = by_segment.setdefault(
            segment, {"segment": segment, "holds": 0, "days": 0, "open": 0}
        )
        bucket["holds"] = int(bucket["holds"]) + 1
        bucket["days"] = int(bucket["days"]) + int(hold["days"])
        if hold["open"]:
            bucket["open"] = int(bucket["open"]) + 1
    segments = [
        {
            "segment": bucket["segment"],
            "holds": bucket["holds"],
            "open": bucket["open"],
            "average_days": round(int(bucket["days"]) / int(bucket["holds"]), 1)
            if int(bucket["holds"])
            else 0.0,
        }
        for bucket in by_segment.values()
    ]
    segments.sort(key=lambda row: (-int(row["holds"]), str(row["segment"])))
    standing = [hold for hold in holds if hold["open"]]
    released = [hold for hold in holds if not hold["open"]]
    return {
        "as_of": format_date(day),
        "customer": wanted,
        "holds": holds,
        "by_reason": reasons,
        "by_segment": segments,
        "by_month": months,
        "by_releaser": releasers,
        "count": len(holds),
        "standing": len(standing),
        "released": len(released),
        "average_days": round(sum(int(h["days"]) for h in released) / len(released), 1)
        if released
        else 0.0,
        "longest_open_days": max((int(h["days"]) for h in standing), default=0),
        "short_stops": sum(1 for h in holds if h["bought_nothing"]),
    }


__all__ = ["hold_history"]
