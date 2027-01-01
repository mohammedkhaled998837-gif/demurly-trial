"""Credit reporting: what customers owe, what they hold, what was given up."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from demurly.domain import credit_segments
from demurly.domain.credit_helpers import (
    credits_ageing,
    credits_by_customer,
    today_iso,
)
from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.dso import dso
from demurly.domain.invoice_guards import positive_cents
from demurly.domain.money import format_cents
from demurly.domain.promises import promise_summary
from demurly.domain.provision import provision
from demurly.domain.receivables import ageing
from demurly.domain.report_types import ExposureReport, ExposureRow
from demurly.domain.reporting import today
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import cheques as cheques_store
from demurly.store import credit_holds as holds_store
from demurly.store import instalments as plans_store
from demurly.store import invoice_balances, organisation, receipts
from demurly.store.db import Database


def exposure(
    db: Database, *, customer_code: str | None = None, over_limit_only: bool = False
) -> ExposureReport:
    """Credit exposure per customer: what they owe against the limit they were given.

    A customer with no limit is reported as unlimited rather than as zero, because
    a zero limit reads as "cannot bill" and that is the opposite of the truth.
    With ``customer_code`` the report answers for one account, which is what a
    credit controller checks before releasing a booking.
    """

    conn = db.connection
    promised = {
        str(row["customer"]): int(row["amount_cents"])
        for row in promise_summary(db, as_of=today_iso())["by_customer"]
    }
    in_hand = cheques_store.held_totals(conn)
    scheduled = plans_store.scheduled_totals(conn)
    wanted = None if customer_code is None else customer_code.strip().upper()
    rows: list[ExposureRow] = []
    for customer in organisation.list_customers(conn, active_only=False):
        if wanted is not None and str(customer["code"]).upper() != wanted:
            continue
        outstanding = invoice_balances.outstanding_cents(conn, int(customer["id"]))
        credit = receipts.credit_balance_cents(conn, int(customer["id"]))
        limit = int(customer["credit_limit_cents"])
        promised_cents = promised.get(str(customer["code"]), 0)
        held = in_hand.get(int(customer["id"]), {"cheques": 0, "amount_cents": 0})
        cheques_cents = int(held["amount_cents"])
        plan = scheduled.get(int(customer["id"]), {"parts": 0, "amount_cents": 0})
        planned_cents = int(plan["amount_cents"])
        rows.append(
            {
                "customer": customer["code"],
                "outstanding_cents": outstanding,
                "outstanding": format_cents(outstanding),
                "credit_cents": credit,
                "credit": format_cents(credit),
                "credit_limit": "unlimited" if limit == 0 else format_cents(limit),
                "credit_limit_cents": limit,
                # Money held on account is already the customer's, so the limit is
                # measured against what is owed after it.
                "headroom": "unlimited"
                if limit == 0
                else format_cents(max(0, limit - (outstanding - credit))),
                # A promise is not money, but it is the difference between what a
                # customer owes and what the desk expects to see soon, so the
                # expected figure keeps it beside the balance rather than inside it.
                "promised_cents": promised_cents,
                "promised": format_cents(promised_cents),
                # A post-dated cheque in the drawer is not money yet either, but it
                # is paper the desk can present, so it belongs beside the promise
                # rather than inside the balance.
                "cheques_cents": cheques_cents,
                "cheques": format_cents(cheques_cents),
                "cheques_held": int(held["cheques"]),
                # A plan is the desk's own promise to take the money later, so the
                # scheduled parts belong beside the promise and not inside the
                # balance the limit is measured against.
                "planned_cents": planned_cents,
                "planned": format_cents(planned_cents),
                "planned_parts": int(plan["parts"]),
                "expected_cents": max(
                    0, outstanding - credit - promised_cents - cheques_cents - planned_cents
                ),
                "expected": format_cents(
                    max(0, outstanding - credit - promised_cents - cheques_cents - planned_cents)
                ),
                "over_limit": limit > 0 and outstanding - credit > limit,
            }
        )
    over = [row for row in rows if row["over_limit"]]
    if over_limit_only:
        rows = over
    return {
        "customer": wanted,
        "over_limit_only": over_limit_only,
        "customers": rows,
        "segments": credit_segments.exposure_by_segment(db, rows),
        "over_limit": [row["customer"] for row in over],
        "total_outstanding_cents": sum(int(row["outstanding_cents"]) for row in rows),
    }


def write_offs(
    db: Database,
    *,
    customer_code: str | None = None,
    start_on: str | None = None,
    end_on: str | None = None,
) -> dict[str, Any]:
    """Every balance the desk has given up, by customer, with the reasons.

    With ``customer_code`` the report answers for one account, which is what a
    manager asks before agreeing to give up another pound. With a window it
    answers for the period asked about, which is how the figure gets into a
    month's numbers rather than a running total nobody can tie to anything.
    """
    conn = db.connection
    wanted = None if customer_code is None else customer_code.strip().upper()
    from demurly.store.money_days import check_window

    check_window(start_on, end_on)
    window = (
        None if start_on is None else parse_date(start_on, field="start_on").isoformat(),
        None if end_on is None else parse_date(end_on, field="end_on").isoformat(),
    )
    rows = conn.execute(
        """
        SELECT v.number, cu.code AS customer_code, e.day AS written_on,-e.cents AS amount_cents,
               w.reason, w.created_by
        FROM money_events e JOIN main.write_offs w ON w.id=e.source_id
        JOIN invoices v ON v.id = w.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE e.event IN ('write_off','write_off_reversal')
            AND (:dated OR (e.event='write_off' AND w.reversed_on IS NULL))
        ORDER BY e.day DESC, w.id DESC
        """,
        {"dated": bool(start_on or end_on)},
    ).fetchall()
    if wanted is not None:
        rows = [row for row in rows if str(row["customer_code"]).upper() == wanted]
    if window[0] is not None:
        rows = [row for row in rows if str(row["written_on"]) >= str(window[0])]
    if window[1] is not None:
        rows = [row for row in rows if str(row["written_on"]) <= str(window[1])]
    total = sum(int(row["amount_cents"]) for row in rows)
    per_customer: dict[str, dict[str, Any]] = {}
    for row in rows:
        code = str(row["customer_code"])
        bucket = per_customer.setdefault(
            code, {"customer": code, "write_offs": 0, "amount_cents": 0}
        )
        bucket["write_offs"] = int(bucket["write_offs"]) + 1
        bucket["amount_cents"] = int(bucket["amount_cents"]) + int(row["amount_cents"])
    by_customer = sorted(per_customer.values(), key=lambda item: -int(item["amount_cents"]))
    for row in by_customer:
        row["amount"] = format_cents(int(row["amount_cents"]))
    by_reason: dict[str, dict[str, Any]] = {}
    for row in rows:
        reason = str(row["reason"] or "").strip() or "no reason recorded"
        bucket = by_reason.setdefault(
            reason.lower(),
            {"reason": reason, "write_offs": 0, "amount_cents": 0, "customers": set()},
        )
        bucket["write_offs"] = int(bucket["write_offs"]) + 1
        bucket["amount_cents"] = int(bucket["amount_cents"]) + int(row["amount_cents"])
        bucket["customers"].add(str(row["customer_code"]))
    reasons = [
        {
            "reason": bucket["reason"],
            "write_offs": bucket["write_offs"],
            "customers": len(bucket["customers"]),
            "amount_cents": int(bucket["amount_cents"]),
            "amount": format_cents(int(bucket["amount_cents"])),
        }
        for bucket in by_reason.values()
    ]
    reasons.sort(key=lambda item: -int(item["amount_cents"]))
    by_actor: dict[str, dict[str, Any]] = {}
    by_month: dict[str, dict[str, Any]] = {}
    for row in rows:
        month = str(row["written_on"])[:7]
        bucket = by_month.setdefault(month, {"month": month, "write_offs": 0, "amount_cents": 0})
        bucket["write_offs"] = int(bucket["write_offs"]) + 1
        bucket["amount_cents"] = int(bucket["amount_cents"]) + int(row["amount_cents"])
    for row in rows:
        actor = str(row["created_by"] or "").strip() or "not recorded"
        bucket = by_actor.setdefault(
            actor, {"actor": actor, "write_offs": 0, "amount_cents": 0, "customers": set()}
        )
        bucket["write_offs"] = int(bucket["write_offs"]) + 1
        bucket["amount_cents"] = int(bucket["amount_cents"]) + int(row["amount_cents"])
        bucket["customers"].add(str(row["customer_code"]))
    actors = [
        {
            "actor": bucket["actor"],
            "write_offs": bucket["write_offs"],
            "customers": len(bucket["customers"]),
            "amount_cents": int(bucket["amount_cents"]),
            "amount": format_cents(int(bucket["amount_cents"])),
        }
        for bucket in by_actor.values()
    ]
    actors.sort(key=lambda item: -int(item["amount_cents"]))
    months = [
        {
            "month": bucket["month"],
            "write_offs": bucket["write_offs"],
            "amount_cents": int(bucket["amount_cents"]),
            "amount": format_cents(int(bucket["amount_cents"])),
        }
        for bucket in sorted(by_month.values(), key=lambda item: str(item["month"]), reverse=True)
    ]
    return {
        "customer": wanted,
        "window": None if window == (None, None) else [window[0], window[1]],
        "by_customer": by_customer,
        "by_segment": credit_segments.roll(db, by_customer, cents_keys=("amount_cents",)),
        "by_reason": reasons,
        "by_month": months,
        "by_actor": actors,
        "total_cents": total,
        "total": format_cents(total),
        "write_offs": [
            {
                "invoice": row["number"],
                "customer": row["customer_code"],
                "written_on": row["written_on"],
                "amount": format_cents(int(row["amount_cents"])),
                "reason": row["reason"],
                "actor": row["created_by"],
            }
            for row in rows
        ],
    }


def unapplied_credits(
    db: Database,
    *,
    as_of: str | None = None,
    customer_code: str | None = None,
    min_days: int | None = None,
    min_amount_cents: int = 0,
) -> dict[str, Any]:
    """Receipts holding money the desk has not put against an invoice yet.

    Money on account is the customer's, not the desk's, so it is reported with the
    day it arrived and how long it has been waiting: a receipt nobody applied is
    either a credit the customer is about to ask for or an allocation somebody
    forgot, and both are the desk's problem.
    """

    day = parse_date(as_of, field="as_of") if as_of else today()
    rows = db.connection.execute(
        """
        SELECT p.id, cu.code AS customer_code, p.received_on, p.reference, p.method,
               p.amount_cents
                 - COALESCE((SELECT SUM(a.amount_cents) FROM allocation_history a
                             WHERE a.payment_id = p.id AND a.applied_on<=:day AND
                             (a.released_on IS NULL OR a.released_on>:day)), 0) AS remaining_cents
        FROM payments p
        JOIN customers cu ON cu.id = p.customer_id
        WHERE p.received_on<=:day AND NOT EXISTS (SELECT 1 FROM payment_reversals r
            WHERE r.payment_id = p.id AND r.reversed_on<=:day)
        ORDER BY p.received_on, p.id
        """,
        {"day": day.isoformat()},
    ).fetchall()
    wanted = None if customer_code is None else customer_code.strip().upper()
    aged = [
        (row, days_between(parse_date(row["received_on"], field="received_on"), day))
        for row in rows
    ]
    credits = [
        {
            "payment": int(row["id"]),
            "customer": row["customer_code"],
            "received_on": row["received_on"],
            "reference": row["reference"],
            "method": row["method"],
            "remaining_cents": int(row["remaining_cents"]),
            "remaining": format_cents(int(row["remaining_cents"])),
            "days_held": days_held,
        }
        for row, days_held in aged
        if int(row["remaining_cents"]) > 0
        and (wanted is None or str(row["customer_code"]).upper() == wanted)
        and (min_days is None or int(days_held) >= min_days)
        and int(row["remaining_cents"]) >= min_amount_cents
    ]
    total = sum(int(credit["remaining_cents"]) for credit in credits)
    held: dict[str, dict[str, Any]] = {}
    for credit in credits:
        method = str(credit["method"] or "not recorded")
        bucket = held.setdefault(
            method, {"method": method, "credits": 0, "amount_cents": 0, "oldest_days": 0}
        )
        bucket["credits"] = int(bucket["credits"]) + 1
        bucket["amount_cents"] = int(bucket["amount_cents"]) + int(credit["remaining_cents"])
        bucket["oldest_days"] = max(int(bucket["oldest_days"]), int(credit["days_held"]))
    by_method = [
        {
            "method": bucket["method"],
            "credits": bucket["credits"],
            "amount_cents": int(bucket["amount_cents"]),
            "amount": format_cents(int(bucket["amount_cents"])),
            "oldest_days": bucket["oldest_days"],
        }
        for bucket in held.values()
    ]
    by_method.sort(key=lambda row: -int(row["amount_cents"]))
    return {
        "as_of": format_date(day),
        "customer": wanted,
        "min_days": min_days,
        "total_cents": total,
        "total": format_cents(total),
        "credits": credits,
        "ageing": credits_ageing(credits),
        "customers": credits_by_customer(credits),
        "by_method": by_method,
        "by_segment": credit_segments.roll(db, credits, cents_keys=("remaining_cents",)),
    }


def credit_check(db: Database, *, customer_code: str, amount: str) -> dict[str, Any]:
    """Whether a customer can take on another amount without going over their limit.

    A controller asks this before releasing a booking or agreeing to a big job: the
    limit means nothing unless someone compares the next piece of business to the
    room left under it. A customer with no limit is answered as unlimited rather
    than refused, because a zero limit is "no limit set", not "no credit".
    """

    wanted = positive_cents(amount, label="an amount to check")
    rows = exposure(db, customer_code=customer_code)["customers"]
    if not rows:
        raise DemurlyError(
            ErrorCode.NOT_FOUND, f"no customer with code {customer_code}", field="customer"
        )
    row = rows[0]
    limit = int(row["credit_limit_cents"])
    if limit == 0:
        return {
            "customer": row["customer"],
            "amount": format_cents(wanted),
            "headroom": "unlimited",
            "after": "unlimited",
            "verdict": "unlimited",
            "over_limit_already": False,
        }
    # Money held on account is the customer's, so it counts against what they owe.
    left = limit - (int(row["outstanding_cents"]) - int(row["credit_cents"]))
    after = left - wanted
    return {
        "customer": row["customer"],
        "amount": format_cents(wanted),
        "headroom": format_cents(max(0, left)),
        "after": format_cents(after),
        "verdict": "ok" if after >= 0 else "over_limit",
        "short_by": None if after >= 0 else format_cents(-after),
        "over_limit_already": bool(row["over_limit"]),
    }


CREDIT_VERDICTS = ("hold", "watch", "ok")


def credit_review(
    db: Database,
    *,
    as_of: str,
    customer_code: str | None = None,
    only: str | None = None,
) -> dict[str, Any]:
    """One page per account for a credit review: what is owed, promised and at risk.

    The exposure report answers whether a customer is over their limit, the ageing
    says how late the money is, the promises say what someone has committed to, and
    the provision says what the desk expects to lose. A credit review is those four
    answers on one line per customer, with a verdict a controller can act on
    without opening four reports and holding the arithmetic in their head.
    """

    wanted = None if customer_code is None else customer_code.strip().upper()
    exposure_rows = {
        str(row["customer"]): row for row in exposure(db, customer_code=wanted)["customers"]
    }
    promised_rows = {
        str(row["customer"]): row
        for row in promise_summary(db, as_of=as_of, customer_code=wanted)["by_customer"]
    }
    ageing_rows = {
        str(row["customer_code"]): row
        for row in ageing(db, as_of=as_of, customer_code=wanted)["customers"]
    }
    provision_rows = {
        str(row["customer"]): row
        for row in provision(db, as_of=as_of, customer_code=wanted)["customers"]
    }
    dso_rows = {
        str(row["customer"]): row for row in dso(db, as_of=as_of, customer_code=wanted)["customers"]
    }
    verdict_wanted = None if only is None else only.strip().lower()
    if verdict_wanted is not None and verdict_wanted not in CREDIT_VERDICTS:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"unknown verdict {only!r}; pick one of {', '.join(CREDIT_VERDICTS)}",
            field="only",
        )
    with db.transaction() as conn:
        held = holds_store.open_hold_details(conn)
        if wanted is not None:
            held = {code: value for code, value in held.items() if code == wanted}
    codes = sorted(set(exposure_rows) | set(promised_rows) | set(ageing_rows) | set(held))
    rows: list[dict[str, Any]] = []
    for code in codes:
        exposure_row: Mapping[str, Any] = exposure_rows.get(code, {})
        ageing_row = ageing_rows.get(code, {})
        provision_row = provision_rows.get(code, {})
        dso_row = dso_rows.get(code, {})
        promised_row = promised_rows.get(code, {})
        late = sum(
            int(ageing_row.get(bucket + "_cents", 0)) for bucket in ("31-60", "61-90", "90+")
        )
        rows.append(
            {
                "customer": code,
                "outstanding": exposure_row.get("outstanding", "0.00"),
                "expected": exposure_row.get("expected", "0.00"),
                "promised": promised_row.get("amount", "0.00"),
                "late": format_cents(late),
                "provision": provision_row.get("provision", "0.00"),
                "dso_days": dso_row.get("dso_days"),
                "over_limit": bool(exposure_row.get("over_limit", False)),
                "late_cents": late,
                "held": code in held,
                "hold_reason": held.get(code, {}).get("reason", ""),
                "held_since": held.get(code, {}).get("placed_on"),
                "days_held": _days_since(held.get(code, {}).get("placed_on"), as_of),
                "verdict": _credit_verdict(
                    over_limit=bool(exposure_row.get("over_limit", False)),
                    late_cents=late,
                    outstanding_cents=int(exposure_row.get("outstanding_cents", 0)),
                    manual_hold=code in held,
                ),
            }
        )
    rows.sort(key=lambda row: (row["verdict"] == "ok", -int(row["late_cents"])))
    if verdict_wanted is not None:
        rows = [row for row in rows if row["verdict"] == verdict_wanted]
    return {
        "as_of": as_of,
        "customer": wanted,
        "only": verdict_wanted,
        "customers": rows,
        "by_segment": credit_segments.review_by_segment(db, rows),
        "holds": [row["customer"] for row in rows if row["verdict"] == "hold"],
        "watches": [row["customer"] for row in rows if row["verdict"] == "watch"],
    }


def _days_since(placed_on: str | None, as_of: str) -> int | None:
    """How long a stop has stood, counted to the review's own day."""
    if placed_on is None:
        return None
    start = parse_date(placed_on, field="placed_on")
    end = parse_date(as_of, field="as_of")
    return max(0, (end - start).days)


def _credit_verdict(
    *,
    over_limit: bool,
    late_cents: int,
    outstanding_cents: int,
    manual_hold: bool = False,
) -> str:
    """How a controller should treat the account today.

    A stop placed by hand is a hold whatever the ledger says, because the person
    who placed it knew something the ledger does not. Otherwise over the limit is a
    hold; more than a quarter of the balance past sixty days is a watch; anything
    else can keep trading. The thresholds are deliberately blunt, because a verdict
    nobody can explain is a verdict nobody follows.
    """
    if manual_hold or over_limit:
        return "hold"
    if outstanding_cents > 0 and late_cents * 4 >= outstanding_cents:
        return "watch"
    if late_cents > 0:
        return "watch"
    return "ok"
