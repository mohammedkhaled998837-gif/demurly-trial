"""What the desk billed, what came in, and what it gave up, month by month."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from demurly.domain.dates import format_date, parse_date
from demurly.domain.money import cents_of, format_cents
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def collections(
    db: Database, *, as_of: str, months: int = 6, customer_code: str | None = None
) -> dict[str, Any]:
    """Billed, collected, written off and promised, for each of the last months.

    A month that billed well and collected badly looks identical to a good month
    in a revenue report, so the two figures belong side by side: the collection
    rate is the share of what was billed that actually arrived, and the promises
    show how much of the shortfall someone has a plan for.
    """
    if months <= 0:
        raise DemurlyError(ErrorCode.INVALID_VALUE, "months must be at least one", field="months")
    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    windows = _months_back(day, months)
    billed = _by_month(db, which="billed", windows=windows, wanted=wanted)
    collected = _by_month(db, which="collected", windows=windows, wanted=wanted)
    written = _by_month(db, which="written_off", windows=windows, wanted=wanted)
    promises = _promises_by_month(db, wanted=wanted)
    rows: list[dict[str, Any]] = []
    for month, start, end in windows:
        billed_cents = billed.get(month, 0)
        collected_cents = collected.get(month, 0)
        rows.append(
            {
                "month": month,
                "window": [format_date(start), format_date(end)],
                "billed_cents": billed_cents,
                "billed": format_cents(billed_cents),
                "collected_cents": collected_cents,
                "collected": format_cents(collected_cents),
                "written_off_cents": written.get(month, 0),
                "written_off": format_cents(written.get(month, 0)),
                "promised": format_cents(promises.get(month, {}).get("promised", 0)),
                "promises_kept": promises.get(month, {}).get("kept", 0),
                "promises_broken": promises.get(month, {}).get("broken", 0),
                "collection_pct": None
                if billed_cents == 0
                else round(collected_cents * 100 / billed_cents, 1),
            }
        )
    by_customer = _by_customer(db, windows=windows, wanted=wanted)
    total_billed = sum(int(row["billed_cents"]) for row in rows)
    total_collected = sum(int(row["collected_cents"]) for row in rows)
    return {
        "as_of": format_date(day),
        "months": months,
        "customer": wanted,
        "rows": rows,
        "by_customer": by_customer,
        "by_segment": _by_segment(db, rows=by_customer),
        "billed_cents": total_billed,
        "billed": format_cents(total_billed),
        "collected_cents": total_collected,
        "collected": format_cents(total_collected),
        "written_off": format_cents(sum(int(row["written_off_cents"]) for row in rows)),
        "collection_pct": None
        if total_billed == 0
        else round(total_collected * 100 / total_billed, 1),
    }


def _months_back(day: date, months: int) -> list[tuple[str, date, date]]:
    """The last few calendar months, oldest first, as (label, first day, last day)."""
    windows: list[tuple[str, date, date]] = []
    year, month = day.year, day.month
    for _ in range(months):
        first = date(year, month, 1)
        following = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
        last = following - timedelta(days=1)
        windows.append((f"{year:04d}-{month:02d}", first, last))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    windows.reverse()
    return windows


_BILLED_SQL = """
    SELECT substr(i.issued_on, 1, 7) AS month, sum(i.total_cents) AS amount_cents
    FROM invoices i
    JOIN customers cu ON cu.id = i.customer_id
    WHERE i.issued_on BETWEEN :start AND :end
      AND i.status <> 'void'
      AND (:customer IS NULL OR cu.code = :customer)
    GROUP BY month
    """

_COLLECTED_SQL = """
    SELECT substr(p.received_on, 1, 7) AS month, sum(p.amount_cents) AS amount_cents
    FROM payments p
    JOIN customers cu ON cu.id = p.customer_id
    WHERE p.received_on BETWEEN :start AND :end
      AND NOT EXISTS (SELECT 1 FROM payment_reversals r WHERE r.payment_id = p.id)
      AND (:customer IS NULL OR cu.code = :customer)
    GROUP BY month
    """

_WRITTEN_OFF_SQL = """
    SELECT substr(w.written_on, 1, 7) AS month, sum(w.amount_cents) AS amount_cents
    FROM write_offs w
    JOIN invoices v ON v.id = w.invoice_id
    JOIN customers cu ON cu.id = v.customer_id
    WHERE w.written_on BETWEEN :start AND :end
      AND w.reversed_on IS NULL
      AND (:customer IS NULL OR cu.code = :customer)
    GROUP BY month
    """

_QUERIES = {
    "billed": _BILLED_SQL,
    "collected": _COLLECTED_SQL,
    "written_off": _WRITTEN_OFF_SQL,
}


def _by_month(
    db: Database,
    *,
    which: str,
    windows: list[tuple[str, date, date]],
    wanted: str | None,
) -> dict[str, int]:
    """Sum one money column per month, honouring the customer filter and reversals."""
    start = min(window[1] for window in windows)
    end = max(window[2] for window in windows)
    rows = db.connection.execute(
        _QUERIES[which],
        {"start": start.isoformat(), "end": end.isoformat(), "customer": wanted},
    ).fetchall()
    return {str(row["month"]): int(row["amount_cents"] or 0) for row in rows}


_PER_CUSTOMER_SQL = """
    SELECT cu.code AS customer_code,
           sum(CASE WHEN src = 'billed' THEN amount_cents ELSE 0 END) AS billed_cents,
           sum(CASE WHEN src = 'collected' THEN amount_cents ELSE 0 END) AS collected_cents
    FROM (
        SELECT i.customer_id AS customer_id, i.total_cents AS amount_cents, 'billed' AS src
        FROM invoices i
        WHERE i.issued_on BETWEEN :start AND :end AND i.status <> 'void'
        UNION ALL
        SELECT p.customer_id, p.amount_cents, 'collected'
        FROM payments p
        WHERE p.received_on BETWEEN :start AND :end
          AND NOT EXISTS (SELECT 1 FROM payment_reversals r WHERE r.payment_id = p.id)
    ) rows
    JOIN customers cu ON cu.id = rows.customer_id
    WHERE (:customer IS NULL OR cu.code = :customer)
    GROUP BY cu.code
    ORDER BY billed_cents DESC
    """


def _by_customer(
    db: Database, *, windows: list[tuple[str, date, date]], wanted: str | None
) -> list[dict[str, Any]]:
    """Billed against collected for each customer over the whole window."""
    start = min(window[1] for window in windows)
    end = max(window[2] for window in windows)
    rows = db.connection.execute(
        _PER_CUSTOMER_SQL,
        {"start": start.isoformat(), "end": end.isoformat(), "customer": wanted},
    ).fetchall()
    out = []
    for row in rows:
        billed = int(row["billed_cents"] or 0)
        collected = int(row["collected_cents"] or 0)
        out.append(
            {
                "customer": row["customer_code"],
                "billed": format_cents(billed),
                "collected": format_cents(collected),
                "collection_pct": None if billed == 0 else round(collected * 100 / billed, 1),
            }
        )
    return out


def _by_segment(db: Database, *, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Billed against collected for each segment over the whole window.

    A trade that bills well and collects badly is invisible in a per-customer list
    sorted by size, because the customers that pay look the same as the ones that
    do not. The rollup is what turns the collection rate into a question about a
    trade rather than about an account.
    """
    from demurly.domain.segments import roll_up, segment_map

    rolled = roll_up(
        [
            {
                "customer": row["customer"],
                "billed_cents": cents_of(row["billed"]),
                "collected_cents": cents_of(row["collected"]),
            }
            for row in rows
        ],
        segments=segment_map(db),
        cents_keys=("billed_cents", "collected_cents"),
    )
    out: list[dict[str, Any]] = []
    for row in rolled:
        billed = int(row["billed_cents"])
        out.append(
            {
                "segment": row["segment"],
                "billed": row["billed"],
                "collected": row["collected"],
                "collection_pct": None
                if billed == 0
                else round(int(row["collected_cents"]) * 100 / billed, 1),
            }
        )
    out.sort(key=lambda row: (row["collection_pct"] is None, row["collection_pct"] or 0.0))
    return out


def _promises_by_month(db: Database, *, wanted: str | None) -> dict[str, dict[str, int]]:
    """Promises made in each month, and how many of them held."""
    from demurly.store import promises as promises_store

    totals: dict[str, dict[str, int]] = {}
    for promise in promises_store.list_promises(db.connection, customer_code=wanted):
        month = str(promise["promised_on"])[:7]
        bucket = totals.setdefault(month, {"promised": 0, "kept": 0, "broken": 0})
        bucket["promised"] += int(promise["amount_cents"])
        if promise["kept_on"] is not None:
            bucket["kept"] += 1
        elif promise["broken_on"] is not None:
            bucket["broken"] += 1
    return totals


__all__ = ["collections"]
