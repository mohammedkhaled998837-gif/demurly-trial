"""What state the book is in, month by month."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def invoice_status_mix(db: Database, *, months: int = 6) -> dict[str, Any]:
    """Invoices grouped by their issue month and status at that month end."""
    rows = fetch_all(
        db.connection,
        """
        WITH settled AS (
            SELECT v.id,substr(v.issued_on,1,7) AS month,v.total_cents,
                substr(v.voided_on,1,7)<=substr(v.issued_on,1,7) AS voided,
                -sum(CASE WHEN e.event IN ('allocation','release') THEN e.cents ELSE 0 END) paid,
                -sum(CASE WHEN e.event IN ('credit_note','credit_reversal')
                          THEN e.cents ELSE 0 END) credited,
                -sum(CASE WHEN e.event IN ('write_off','write_off_reversal')
                          THEN e.cents ELSE 0 END) lost
            FROM invoices v LEFT JOIN money_events e ON e.invoice_id=v.id
                AND substr(e.day,1,7)<=substr(v.issued_on,1,7)
            GROUP BY v.id
        )
        SELECT month, CASE
            WHEN voided THEN 'void'
            WHEN paid>=total_cents THEN 'paid'
            WHEN paid+credited>=total_cents THEN 'credited'
            WHEN paid+credited+lost>=total_cents THEN 'written_off'
            WHEN paid+credited+lost>0 THEN 'partially_paid'
            ELSE 'issued' END AS status,
            count(*) AS invoices, sum(total_cents) AS cents
        FROM settled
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
