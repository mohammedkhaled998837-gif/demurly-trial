"""The month-end pack a desk argues over, and the previous month to compare it with."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from demurly.domain.exposure import overdue
from demurly.domain.held import held as held_money
from demurly.domain.money import cents_of, format_cents
from demurly.domain.vat import vat_return
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def previous_month(month: str) -> str:
    """The month before the one given, as yyyy-mm."""
    year, number = int(month[:4]), int(month[5:])
    if number == 1:
        return f"{year - 1}-12"
    return f"{year}-{number - 1:02d}"


def monthly_pack(db: Database, *, month: str, compare: bool = False) -> dict[str, Any]:
    """One month-end pack: periods, revenue, disputes and overdue money.

    With ``compare`` the pack also carries the previous month and the change in
    the figures a desk argues about: invoiced money, waived money, overdue money
    and billable days. A month that looks fine on its own can still be a month
    where disputes doubled.
    """
    start, end = _window(month)
    from demurly.store.history import at_day
    from demurly.store.money_days import movements

    with at_day(db, end.isoformat()):
        pack: dict[str, Any] = {
            "month": month,
            "movements": [
                {
                    "day": r["day"],
                    "event": r["event"],
                    "customer": r["customer"],
                    "invoice": r["number"],
                    "amount": format_cents(r["cents"]),
                    "vat": format_cents(r["tax"]),
                }
                for r in movements(db.connection, start=start.isoformat(), end=end.isoformat())
            ],
            "window": [start.isoformat(), end.isoformat()],
            "periods": _periods(db, start, end),
            "invoices": _invoices(db, month),
            "disputes": _disputes(db, start, end),
            "held": _held(db, end),
            "dso": _dso(db, end),
            "provision": _provision(db, end),
            "promises": _promises(db, end),
            "credit": _credit(db, end),
            "segments": _segments(db, end),
            "overdue": _overdue(db, end),
            "accrual": _accrual(db, end),
            "plans": _plans(db, end),
            "cheques": _cheques(db, end),
            "vat_output": vat_return(db, start_on=start.isoformat(), end_on=end.isoformat())[
                "total_vat"
            ],
        }
    if compare:
        pack.update(_against_previous(db, month, pack))
    return pack


def _window(month: str) -> tuple[date, date]:
    """The first and last day of a month written as yyyy-mm."""
    if len(month) != 7 or month[4] != "-" or not (month[:4] + month[5:]).isdigit():
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, f"month must look like 2026-01; got {month!r}", field="month"
        )
    year, month_number = int(month[:4]), int(month[5:])
    if not 1 <= month_number <= 12:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, f"month number out of range in {month!r}", field="month"
        )
    start = date(year, month_number, 1)
    end = date(year + (month_number == 12), (month_number % 12) + 1, 1) - timedelta(days=1)
    return start, end


def _periods(db: Database, start: date, end: date) -> list[dict[str, Any]]:
    """Periods whose clock closed in the month, per charge kind.

    A box discharged in November and taken out in December is one charge, and it
    belongs to December: counted by its last day, every charge is in exactly one
    pack, and it is the month that could bill it.
    """
    rows = db.connection.execute(
        """
        SELECT charge_kind, count(*) AS periods, sum(billable_days) AS billable_days,
               sum(amount_cents) AS amount_cents
        FROM charge_periods
        WHERE end_on BETWEEN :start AND :end AND status <> 'void'
        GROUP BY charge_kind
        ORDER BY charge_kind
        """,
        {"start": start.isoformat(), "end": end.isoformat()},
    ).fetchall()
    return [
        {
            "charge_kind": row["charge_kind"],
            "periods": int(row["periods"]),
            "billable_days": int(row["billable_days"] or 0),
            "amount": format_cents(int(row["amount_cents"] or 0)),
        }
        for row in rows
    ]


def _invoices(db: Database, month: str) -> dict[str, Any]:
    """How many invoices the month issued, and for how much."""
    row = db.connection.execute(
        """
        SELECT sum(issued) AS invoices, sum(total_cents) AS total_cents
        FROM revenue_events
        WHERE substr(issued_on, 1, 7) = :month
        """,
        {"month": month},
    ).fetchone()
    count = int(row["invoices"] or 0) if row is not None else 0
    total = int(row["total_cents"] or 0) if row is not None else 0
    return {"count": count, "total": format_cents(total)}


def _disputes(db: Database, start: date, end: date) -> dict[str, Any]:
    """Count claims at opening and recognise waivers at decision."""
    row = db.connection.execute(
        """
        SELECT (SELECT count(*) FROM disputes WHERE opened_on BETWEEN :start AND :end)
                  AS disputes,
               coalesce(-sum(cents),0) AS waived
        FROM money_events WHERE event='dispute_waiver' AND day BETWEEN :start AND :end
        """,
        {"start": start.isoformat(), "end": end.isoformat()},
    ).fetchone()
    return {"count": int(row["disputes"]), "waived": format_cents(int(row["waived"]))}


def _held(db: Database, end: date) -> dict[str, Any]:
    """What open disputes were keeping off the ledger on the last day of the month.

    A frozen period is neither invoiced nor overdue, so without this line the pack
    reads as a clean month while the money is simply stuck.
    """
    rows = held_money(db, as_of=end.isoformat())
    return {
        "disputes": len(rows["disputes"]),
        "customers": len(rows["customers"]),
        "amount": rows["held"],
        "amount_cents": rows["held_cents"],
    }


def _credit(db: Database, end: date) -> dict[str, Any]:
    """What the credit review said about the book on the last day of the month.

    A month can close with the money looking fine and three accounts stopped by
    hand, which is the shape of a month that goes bad next quarter. The pack
    carries the count of stops, the number on watch and the money past sixty days
    so the figure is in front of whoever reads the pack rather than in a report
    nobody ran.
    """
    from demurly.domain.credit_reporting import credit_review

    review = credit_review(db, as_of=end.isoformat())
    late_cents = sum(int(row["late_cents"]) for row in review["customers"])
    return {
        "holds": len(review["holds"]),
        "watches": len(review["watches"]),
        "accounts": len(review["customers"]),
        "late_cents": late_cents,
        "late": format_cents(late_cents),
        "stopped": ",".join(review["holds"]),
    }


def _segments(db: Database, end: date) -> list[dict[str, Any]]:
    """The month's book per segment, on the figures a trade is judged on.

    A month-end pack that only totals the book hides the trade that is slowing
    down, so the pack carries the same segment page the desk reads, measured to
    the last day of the month.
    """
    from demurly.domain.segment_report import segment_report

    rows: list[dict[str, Any]] = segment_report(db, as_of=end.isoformat())["segments"]
    return rows


def _dso(db: Database, end: date) -> dict[str, Any]:
    """How long the book was taking to pay on the last day of the month."""
    from demurly.domain.dso import dso

    payload = dso(db, as_of=end.isoformat(), days=90)
    return {"dso_days": payload["dso_days"], "outstanding": payload["outstanding"]}


def _dso_change(now: dict[str, Any], before: dict[str, Any]) -> float | None:
    """The move in the figure between two months, when both have one."""
    if now["dso_days"] is None or before["dso_days"] is None:
        return None
    return round(float(now["dso_days"]) - float(before["dso_days"]), 1)


def _provision(db: Database, end: date) -> dict[str, Any]:
    """The doubtful-debt allowance the ageing supported that day."""
    from demurly.domain.provision import provision

    payload = provision(db, as_of=end.isoformat())
    return {
        "provision_cents": payload["provision_cents"],
        "provision": payload["provision"],
        "balance": payload["balance"],
    }


def _promises(db: Database, end: date) -> dict[str, Any]:
    """What customers had promised, and how much of it was still standing."""
    from demurly.domain.promises import promise_summary

    payload = promise_summary(db, as_of=end.isoformat())
    return {
        "standing": len(payload["standing"]),
        "late": len(payload["late"]),
        "promised": payload["promised"],
        "kept_pct": payload["kept_pct"],
    }


def _overdue(db: Database, end: date) -> dict[str, Any]:
    """What was still overdue on the last day of the month."""
    rows = overdue(db, as_of=end.isoformat())
    return {
        "invoices": len(rows["invoices"]),
        "outstanding": format_cents(rows["outstanding_cents"]),
    }


def _accrual(db: Database, end: date) -> dict[str, Any]:
    """What the equipment still out was costing on the last day of the month.

    A month-end pack that counts only invoices hides the money the month has
    already earned and not billed yet, which is the number the next month starts
    with.
    """
    from demurly.domain.accrual import accrual

    payload = accrual(db, as_of=end.isoformat())
    return {
        "clocks": payload["count"],
        "accrued": payload["accrued"],
        "demurrage": payload["demurrage"],
        "detention": payload["detention"],
        "unpriced": payload["unpriced_count"],
    }


def _plans(db: Database, end: date) -> dict[str, Any]:
    """How much of the overdue book the desk has agreed to take in parts."""
    from demurly.domain.instalments import instalment_plans

    payload = instalment_plans(db, as_of=end.isoformat())
    return {
        "plans": payload["count"],
        "slipped": payload["slipped_count"],
        "scheduled_cents": payload["scheduled_cents"],
        "scheduled": format_cents(payload["scheduled_cents"]),
    }


def _cheques(db: Database, end: date) -> dict[str, Any]:
    """The paper in the drawer at month end, and what came back during the month."""
    from demurly.domain.cheques import cheque_register

    payload = cheque_register(db, as_of=end.isoformat())
    return {
        "held": payload["held"],
        "held_count": payload["held_count"],
        "overdue": payload["overdue"],
        "bounced": payload["bounced"],
    }


def _against_previous(db: Database, month: str, pack: dict[str, Any]) -> dict[str, Any]:
    """The previous month and the change in the figures a desk argues about."""
    earlier = previous_month(month)
    previous = monthly_pack(db, month=earlier, compare=False)
    return {
        "previous_month": earlier,
        "change": {
            "invoiced_cents": cents_of(pack["invoices"]["total"])
            - cents_of(previous["invoices"]["total"]),
            "invoices": pack["invoices"]["count"] - previous["invoices"]["count"],
            "waived_cents": cents_of(pack["disputes"]["waived"])
            - cents_of(previous["disputes"]["waived"]),
            "disputes": pack["disputes"]["count"] - previous["disputes"]["count"],
            "outstanding_cents": cents_of(pack["overdue"]["outstanding"])
            - cents_of(previous["overdue"]["outstanding"]),
            "held_cents": pack["held"]["amount_cents"] - previous["held"]["amount_cents"],
            "dso_days": _dso_change(pack["dso"], previous["dso"]),
            "provision_cents": pack["provision"]["provision_cents"]
            - previous["provision"]["provision_cents"],
            "billable_days": sum(item["billable_days"] for item in pack["periods"])
            - sum(item["billable_days"] for item in previous["periods"]),
            "vat_output_cents": cents_of(pack["vat_output"]) - cents_of(previous["vat_output"]),
        },
    }
