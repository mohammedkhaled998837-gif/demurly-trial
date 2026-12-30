"""Which clock earns: demurrage, detention or interest, month by month.

The two clocks fail in opposite ways. Demurrage runs at the terminal and depends on
how fast the port releases the box; detention runs after the gate and depends on
how fast the customer brings it back. A month where the mix swings is a month where
something changed upstream or downstream, and a tariff decided on one total hides
that. This splits the billed money by charge kind and shows the share each one
carries.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def charge_mix(
    db: Database,
    *,
    since: str | None = None,
    customer_code: str | None = None,
) -> dict[str, Any]:
    """Billed money per charge kind, with each kind's share of the month and the book.

    Only lines that came from a priced period count: interest and manual lines are
    billed work of a different sort, and folding them into the demurrage share
    would make the mix say something it does not measure.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT v.issued_on, p.charge_kind AS kind, SUM(l.amount_cents) AS cents,
               cu.code AS customer_code, cu.segment AS segment
        FROM invoice_lines l
        JOIN invoices v ON v.id = l.invoice_id
        JOIN charge_periods p ON p.id = l.period_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE v.status <> 'void' AND (:since IS NULL OR v.issued_on >= :since)
        GROUP BY v.issued_on, p.charge_kind, cu.code, cu.segment
        """,
        {"since": since},
    )
    wanted = None if customer_code is None else customer_code.strip().upper()
    months: dict[str, dict[str, int]] = {}
    kinds: dict[str, int] = {}
    segments: dict[str, dict[str, int]] = {}
    for row in rows:
        code = str(row["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        month = str(row["issued_on"])[:7]
        kind = str(row["kind"])
        cents = int(row["cents"] or 0)
        bucket = months.setdefault(month, {})
        bucket[kind] = bucket.get(kind, 0) + cents
        kinds[kind] = kinds.get(kind, 0) + cents
        bucket = segments.setdefault(str(row["segment"] or "unassigned"), {})
        bucket[kind] = bucket.get(kind, 0) + cents
    kind_names = sorted(kinds, key=lambda name: -kinds[name])
    month_rows: list[dict[str, Any]] = []
    for month in sorted(months):
        amounts = months[month]
        total = sum(amounts.values())
        entry: dict[str, Any] = {
            "month": month,
            "total_cents": total,
            "total": format_cents(total),
        }
        for kind in kind_names:
            cents = int(amounts.get(kind, 0))
            entry[f"{kind}_cents"] = cents
            entry[kind] = format_cents(cents)
            entry[f"{kind}_share"] = round(100.0 * cents / total, 1) if total else 0.0
        month_rows.append(entry)
    segment_rows: list[dict[str, Any]] = []
    for segment in segments:
        amounts = segments[segment]
        total = sum(amounts.values())
        entry = {"segment": segment, "total_cents": total, "total": format_cents(total)}
        for kind in kind_names:
            cents = int(amounts.get(kind, 0))
            entry[f"{kind}_cents"] = cents
            entry[kind] = format_cents(cents)
            entry[f"{kind}_share"] = round(100.0 * cents / total, 1) if total else 0.0
        segment_rows.append(entry)
    segment_rows.sort(key=lambda row: -int(row["total_cents"]))
    total_cents = sum(kinds.values())
    return {
        "since": since,
        "customer": wanted,
        "kinds": kind_names,
        "months": month_rows,
        "by_segment": segment_rows,
        "by_kind": [
            {
                "kind": kind,
                "amount_cents": kinds[kind],
                "amount": format_cents(kinds[kind]),
                "share": round(100.0 * kinds[kind] / total_cents, 1) if total_cents else 0.0,
            }
            for kind in kind_names
        ],
        "total_cents": total_cents,
        "total": format_cents(total_cents),
    }


__all__ = ["charge_mix"]
