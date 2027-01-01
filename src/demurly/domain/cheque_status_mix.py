"""What became of the paper, month by month."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def cheque_status_mix(db: Database, *, months: int = 6) -> dict[str, Any]:
    """Cheques grouped by receipt month and their status at its close.

    A month where a third of the paper bounced is a month the drawer took cheques it
    should have refused, and the split only shows once the month has closed. The last
    few months are shown, because a running total of every cheque ever taken says
    nothing about the drawer today.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT substr(ch.received_on,1,7) AS month, coalesce((
            SELECT status FROM (
                SELECT id,status,settled_on,NULL AS redeposited_on FROM cheques
                UNION ALL SELECT id,status,settled_on,redeposited_on FROM cheque_history
            ) e WHERE e.id=ch.id AND substr(e.settled_on,1,7)<=substr(ch.received_on,1,7)
              AND (e.redeposited_on IS NULL OR
                   substr(e.redeposited_on,1,7)>substr(ch.received_on,1,7))
            LIMIT 1),'held') AS state,
            count(*) AS cheques,sum(ch.amount_cents) AS cents
        FROM cheques ch
        GROUP BY month,state
        ORDER BY month DESC, cheques DESC, state
        """,
        {},
    )
    months_seen: list[str] = []
    for row in rows:
        if row["month"] not in months_seen:
            months_seen.append(row["month"])
    keep = set(months_seen[: max(months, 1)])
    per_month: list[dict[str, Any]] = []
    for row in rows:
        if row["month"] not in keep:
            continue
        per_month.append(
            {
                "month": row["month"],
                "status": row["state"],
                "cheques": int(row["cheques"]),
                "amount": format_cents(int(row["cents"])),
                "amount_cents": int(row["cents"]),
            }
        )
    summary: list[dict[str, Any]] = []
    by_status: dict[str, int] = {}
    count_by_status: dict[str, int] = {}
    for row in per_month:
        status = str(row["status"])
        by_status[status] = by_status.get(status, 0) + int(row["amount_cents"])
        count_by_status[status] = count_by_status.get(status, 0) + int(row["cheques"])
    total = sum(count_by_status.values())
    for status, count in sorted(count_by_status.items(), key=lambda item: (-item[1], item[0])):
        summary.append(
            {
                "status": status,
                "cheques": count,
                "share": round(100.0 * count / total, 1) if total else 0.0,
                "amount": format_cents(by_status.get(status, 0)),
            }
        )
    return {
        "months": [month for month in months_seen if month in keep],
        "rows": per_month,
        "summary": summary,
        "cheques": total,
        "amount_cents": sum(by_status.values()),
        "amount": format_cents(sum(by_status.values())),
    }


__all__ = ["cheque_status_mix"]
