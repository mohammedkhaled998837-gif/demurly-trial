"""What state the book is in, month by month."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def invoice_status_mix(db: Database, *, months: int = 6) -> dict[str, Any]:
    """Invoices grouped by the month they were issued in and the state they are in now.

    The state is today's, not the month's, so a month that looked settled in the report
    may since have gone back to open; that is the honest reading, because the desk cares
    what is still owed rather than what was owed then. Only the last few months are
    shown, and the share is of the bills rather than of the money.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT substr(issued_on, 1, 7) AS month, status,
               count(*) AS invoices, coalesce(sum(total_cents), 0) AS cents
        FROM invoices
        GROUP BY month, status
        ORDER BY month DESC, invoices DESC, status
        """,
        {},
    )
    months_seen: list[str] = []
    for row in rows:
        if row["month"] not in months_seen:
            months_seen.append(row["month"])
    keep = set(months_seen[: max(months, 1)])
    per_month: list[dict[str, Any]] = []
    totals: dict[str, list[int]] = {}
    for row in rows:
        if row["month"] not in keep:
            continue
        count = int(row["invoices"])
        cents = int(row["cents"])
        per_month.append(
            {
                "month": row["month"],
                "status": row["status"],
                "invoices": count,
                "amount": format_cents(cents),
            }
        )
        slot = totals.setdefault(str(row["month"]), [0, 0])
        slot[0] += count
        slot[1] += cents
    summary: list[dict[str, Any]] = []
    status_count: dict[str, int] = {}
    for row in per_month:
        status = str(row["status"])
        status_count[status] = status_count.get(status, 0) + int(row["invoices"])
    overall = sum(status_count.values())
    for status, count in sorted(status_count.items(), key=lambda item: (-item[1], item[0])):
        summary.append(
            {
                "status": status,
                "invoices": count,
                "share": round(100.0 * count / overall, 1) if overall else 0.0,
            }
        )
    return {
        "months": [month for month in months_seen if month in keep],
        "rows": per_month,
        "summary": summary,
        "invoices": overall,
        "amount": format_cents(sum(slot[1] for slot in totals.values())),
    }


__all__ = ["invoice_status_mix"]
