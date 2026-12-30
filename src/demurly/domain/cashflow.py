"""When the money the desk is owed is due to arrive, week by week."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from demurly.domain.balances import outstanding_cents
from demurly.domain.dates import add_days, format_date, parse_date
from demurly.domain.money import format_cents
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import reports
from demurly.store.db import Database


def week_start(day: date) -> date:
    """The Monday of the week a date falls in."""
    return day - timedelta(days=day.weekday())


def cashflow(
    db: Database,
    *,
    as_of: str,
    weeks: int = 8,
    customer_code: str | None = None,
    with_promises: bool = False,
    with_plans: bool = False,
    with_cheques: bool = False,
) -> dict[str, Any]:
    """Outstanding invoices grouped by the week they fall due.

    A dunning list says what is late; a cashier planning the week needs to know
    what is coming, and a customer with a promise to pay lands in the week the
    invoice was due rather than the week someone remembered it. Invoices already
    past due land in the first week, because that money is the most certain to
    need chasing.

    With ``with_promises`` each week also carries the money a customer has
    promised for it, because a week where the promise covers the invoices is a
    week the cashier can stop worrying about.

    With ``with_plans`` an invoice on a kept plan lands in the weeks its parts are
    due rather than the week the invoice was due. A forecast that put a whole
    planned invoice in the first week would show money arriving that nobody has
    promised for that week, and hide the four weeks it is actually coming in.
    """
    if weeks <= 0:
        raise DemurlyError(ErrorCode.INVALID_VALUE, "weeks must be at least one", field="weeks")
    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    first = week_start(day)
    starts = [first + timedelta(weeks=index) for index in range(weeks)]
    counts = dict.fromkeys(starts, 0)
    amounts = dict.fromkeys(starts, 0)
    later_count = 0
    later_amount = 0
    total = 0
    planned_weeks: dict[str, int] = {}
    planned_cents = 0
    for invoice in reports.open_invoices_with_paid(db.connection, as_of=day.isoformat()):
        code = str(invoice["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        due = outstanding_cents(invoice)
        if due <= 0:
            continue
        total += due
        parts = _plan_parts(db, invoice=str(invoice["number"]), day=day) if with_plans else []
        if parts:
            planned_cents += sum(int(part["amount_cents"]) for part in parts)
            for part in parts:
                part_due = parse_date(part["due_on"], field="due_on")
                index = (week_start(part_due) - first).days // 7
                if index < 0:
                    index = 0
                if index >= weeks:
                    continue
                key = format_date(first + timedelta(weeks=index))
                planned_weeks[key] = planned_weeks.get(key, 0) + int(part["amount_cents"])
            continue
        index = (week_start(parse_date(invoice["due_on"], field="due_on")) - first).days // 7
        if index < 0:
            counts[first] += 1
            amounts[first] += due
        elif index < weeks:
            start = starts[index]
            counts[start] += 1
            amounts[start] += due
        else:
            later_count += 1
            later_amount += due
    rows: list[dict[str, Any]] = [
        {
            "week_start": format_date(start),
            "invoices": counts[start],
            "amount_cents": amounts[start],
            "amount": format_cents(amounts[start]),
        }
        for start in starts
    ]
    if later_count:
        rows.append(
            {
                "week_start": "later",
                "invoices": later_count,
                "amount_cents": later_amount,
                "amount": format_cents(later_amount),
            }
        )
    if with_plans:
        for row in rows:
            extra = planned_weeks.get(str(row["week_start"]), 0)
            row["planned_cents"] = extra
            row["planned"] = format_cents(extra)
    cheques_cents = 0
    if with_cheques:
        paper = _cheques_by_week(db, first=first, weeks=weeks, wanted=wanted)
        cheques_cents = sum(paper.values())
        for row in rows:
            extra = paper.get(str(row["week_start"]), 0)
            due = int(row["amount_cents"])
            row["cheques_cents"] = extra
            row["cheques"] = format_cents(extra)
            row["net_cents"] = max(0, due - extra)
            row["net"] = format_cents(max(0, due - extra))
    if with_promises:
        promised = _promised_by_week(db, first=first, weeks=weeks, wanted=wanted)
        for row in rows:
            extra = promised.get(str(row["week_start"]), 0)
            row["promised_cents"] = extra
            row["promised"] = format_cents(extra)
    return {
        "as_of": format_date(day),
        "customer": wanted,
        "with_promises": with_promises,
        "with_plans": with_plans,
        "with_cheques": with_cheques,
        "cheques_cents": cheques_cents,
        "cheques": format_cents(cheques_cents),
        "planned_cents": planned_cents,
        "planned": format_cents(planned_cents),
        "weeks": weeks,
        "week_start": format_date(first),
        "to": format_date(add_days(first, weeks * 7 - 1)),
        "weeks_rows": rows,
        "total_cents": total,
        "total": format_cents(total),
    }


def _cheques_by_week(
    db: Database, *, first: date, weeks: int, wanted: str | None
) -> dict[str, int]:
    """The paper in the drawer, by the week it can be presented.

    A cheque is not an invoice payment until it clears, so it never joins the
    week's money. It is shown next to it, because a week whose money is already
    sitting in the drawer as paper is a week the cashier can leave alone.
    """
    from demurly.store import cheques as cheques_store

    totals: dict[str, int] = {}
    for cheque in cheques_store.list_cheques(db.connection, status="held"):
        code = str(cheque["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        due = parse_date(str(cheque["due_on"]), field="due_on")
        index = (week_start(due) - first).days // 7
        index = max(0, index)
        if index >= weeks:
            continue
        key = format_date(first + timedelta(weeks=index))
        totals[key] = totals.get(key, 0) + int(cheque["amount_cents"])
    return totals


def _plan_parts(db: Database, *, invoice: str, day: date) -> list[dict[str, Any]]:
    """The unsettled parts of the plan on an invoice, if it is on one that is kept."""
    from demurly.store import instalments as plans_store

    status = plans_store.plan_status_by_invoice(db.connection, as_of=format_date(day))
    plan = status.get(invoice)
    if plan is None:
        return []
    parts = plans_store.instalments_for(db.connection, int(plan["plan_id"]))
    return [
        {"due_on": part["due_on"], "amount_cents": int(part["amount_cents"])}
        for part in parts
        if part["settled_on"] is None
    ]


def _promised_by_week(
    db: Database, *, first: date, weeks: int, wanted: str | None
) -> dict[str, int]:
    """The money promised for each week, keyed by the week it was promised for."""
    from demurly.store import promises as promises_store

    totals: dict[str, int] = {}
    for promise in promises_store.list_promises(db.connection, open_only=True):
        if wanted is not None and str(promise["customer_code"]).upper() != wanted:
            continue
        promised_on = parse_date(promise["promised_on"], field="promised_on")
        index = (week_start(promised_on) - first).days // 7
        if index < 0:
            index = 0
        if index >= weeks:
            continue
        key = format_date(first + timedelta(weeks=index))
        totals[key] = totals.get(key, 0) + int(promise["amount_cents"])
    return totals


__all__ = ["cashflow", "week_start"]
