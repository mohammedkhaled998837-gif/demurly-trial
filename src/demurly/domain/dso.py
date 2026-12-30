"""Days sales outstanding: how long the book actually takes to pay."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from demurly.domain.dates import add_days, format_date, parse_date
from demurly.domain.money import format_cents
from demurly.domain.segments import segment_map
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def dso(
    db: Database,
    *,
    as_of: str,
    days: int = 90,
    customer_code: str | None = None,
) -> dict[str, Any]:
    """The average number of days the desk waits to be paid, per customer.

    The figure is the classic one: what is owed today, divided by the money billed
    over a window, times the length of that window. It answers the question a
    manager asks after a good month and a bad one - is the book collecting faster
    or slower than it was - and a customer with no billing in the window has no
    figure at all rather than a zero that reads as instant payment.
    """
    if days <= 0:
        raise DemurlyError(ErrorCode.INVALID_VALUE, "days must be at least one", field="days")
    day = parse_date(as_of, field="as_of")
    start = add_days(day, -days)
    wanted = None if customer_code is None else customer_code.strip().upper()
    segments = segment_map(db)
    conn = db.connection
    billed = _billed_by_customer(conn, start_on=start.isoformat(), end_on=day.isoformat())
    owed = _outstanding_by_customer(conn, as_of=day.isoformat())
    codes = sorted({code for code in (*billed, *owed) if wanted is None or code == wanted})
    rows: list[dict[str, Any]] = []
    for code in codes:
        sales = billed.get(code, 0)
        outstanding = owed.get(code, 0)
        rows.append(
            {
                "customer": code,
                "billed_cents": sales,
                "billed": format_cents(sales),
                "outstanding_cents": outstanding,
                "outstanding": format_cents(outstanding),
                "dso_days": None if sales == 0 else round(outstanding * days / sales, 1),
            }
        )
    rows.sort(key=lambda row: (row["dso_days"] is None, -(row["dso_days"] or 0)))
    total_sales = sum(int(row["billed_cents"]) for row in rows)
    total_owed = sum(int(row["outstanding_cents"]) for row in rows)
    return {
        "as_of": format_date(day),
        "window": [format_date(start), format_date(day)],
        "days": days,
        "customer": wanted,
        "customers": rows,
        "segments": _by_segment(rows=rows, days=days, segments=segments),
        "billed_cents": total_sales,
        "billed": format_cents(total_sales),
        "outstanding_cents": total_owed,
        "outstanding": format_cents(total_owed),
        "dso_days": None if total_sales == 0 else round(total_owed * days / total_sales, 1),
    }


def _by_segment(
    *, rows: list[dict[str, Any]], days: int, segments: dict[str, str]
) -> list[dict[str, Any]]:
    """The same figure per customer segment, which is how a desk argues about it.

    A book can collect in sixty days and still be in trouble if one segment is at
    a hundred and another at twenty: the average hides which half is the problem.
    A customer with no segment is reported as unassigned rather than dropped, so
    the segments always add up to the book.
    """
    from demurly.domain.segments import roll_up

    rolled = roll_up(
        rows,
        segments=segments,
        cents_keys=("billed_cents", "outstanding_cents"),
        count_key="customers",
    )
    out: list[dict[str, Any]] = []
    for row in rolled:
        sales = int(row["billed_cents"])
        out.append(
            {
                "segment": row["segment"],
                "customers": int(row["customers"]),
                "billed": row["billed"],
                "outstanding": row["outstanding"],
                "dso_days": None
                if sales == 0
                else round(int(row["outstanding_cents"]) * days / sales, 1),
            }
        )
    out.sort(key=lambda row: (row["dso_days"] is None, -(row["dso_days"] or 0)))
    return out


def dso_trend(
    db: Database, *, as_of: str, months: int = 6, days: int = 90, customer_code: str | None = None
) -> dict[str, Any]:
    """The same figure measured at the end of each of the last few months.

    One number tells a manager where the book stands; a series tells them which
    way it is going, and a month where the figure jumped is the month to look at.
    """
    from demurly.domain.dates import parse_date

    if months <= 0:
        raise DemurlyError(ErrorCode.INVALID_VALUE, "months must be at least one", field="months")
    day = parse_date(as_of, field="as_of")
    points: list[dict[str, Any]] = []
    year, month = day.year, day.month
    for _ in range(months):
        last_day = _month_end(year, month)
        point = dso(
            db,
            as_of=last_day.isoformat(),
            days=days,
            customer_code=customer_code,
        )
        points.append(
            {
                "month": f"{year:04d}-{month:02d}",
                "as_of": point["as_of"],
                "billed": point["billed"],
                "outstanding": point["outstanding"],
                "dso_days": point["dso_days"],
            }
        )
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    points.reverse()
    return {
        "as_of": format_date(day),
        "months": months,
        "days": days,
        "customer": customer_code,
        "points": points,
        "change": _change(points),
    }


def _change(points: list[dict[str, Any]]) -> float | None:
    """How much the figure moved between the first and last month of the series."""
    if len(points) < 2:
        return None
    first = points[0]["dso_days"]
    last = points[-1]["dso_days"]
    if first is None or last is None:
        return None
    return round(float(last) - float(first), 1)


def _month_end(year: int, month: int) -> date:
    """The last day of a calendar month."""

    following = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return following - timedelta(days=1)


def _billed_by_customer(conn: Any, *, start_on: str, end_on: str) -> dict[str, int]:
    """Money billed to each customer in the window, void invoices left out."""
    rows = conn.execute(
        """
        SELECT cu.code AS customer_code, sum(i.total_cents) AS total_cents
        FROM invoices i
        JOIN customers cu ON cu.id = i.customer_id
        WHERE i.status <> 'void'
          AND i.issued_on BETWEEN :start AND :end
        GROUP BY cu.code
        """,
        {"start": start_on, "end": end_on},
    ).fetchall()
    return {str(row["customer_code"]): int(row["total_cents"] or 0) for row in rows}


def _outstanding_by_customer(conn: Any, *, as_of: str) -> dict[str, int]:
    """What each customer still owes on the day asked about."""
    from demurly.domain.balances import outstanding_cents
    from demurly.store import reports

    totals: dict[str, int] = {}
    for invoice in reports.open_invoices_with_paid(conn, as_of=as_of):
        due = outstanding_cents(invoice)
        if due <= 0:
            continue
        code = str(invoice["customer_code"])
        totals[code] = totals.get(code, 0) + due
    return totals


__all__ = ["dso"]
