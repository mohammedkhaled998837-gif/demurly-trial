"""One account on one page: what it owes, what it agreed, and what is in the drawer.

A controller taking a call about a customer opens four reports to answer it: the
ageing, the exposure, the plans and the cheques. This is those four put together
in the order the call happens, so the answer is one command rather than four.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from demurly.domain.cheques import cheque_register
from demurly.domain.credit_reporting import exposure
from demurly.domain.dunning import dunning
from demurly.domain.instalments import instalment_plans
from demurly.domain.money import format_cents
from demurly.domain.promises import promise_summary
from demurly.domain.receivables import ageing
from demurly.domain.risk_score import risk_scores
from demurly.domain.shortfalls import shortfalls
from demurly.domain.statement import statement
from demurly.store import credit_holds as holds_store
from demurly.store import customers as customer_store
from demurly.store import receipts
from demurly.store.db import Database


def customer_page(db: Database, *, customer_code: str, as_of: str) -> dict[str, Any]:
    """Everything a controller needs about one account, on the day asked about.

    The page carries the verdict and the reason behind it, so the call can be
    answered without opening the reports it was assembled from.
    """
    conn = db.connection
    customer = customer_store.get_customer(conn, customer_code)
    code = str(customer["code"])
    exposure_row = _first(exposure(db, customer_code=code)["customers"])
    ageing_row = _first(ageing(db, as_of=as_of, customer_code=code)["customers"])
    plans = instalment_plans(db, as_of=as_of, customer_code=code)["plans"]
    cheques = cheque_register(db, as_of=as_of, customer_code=code)
    promises = promise_summary(db, as_of=as_of, customer_code=code)
    gaps = shortfalls(db, as_of=as_of, customer_code=code)["invoices"]
    run = dunning(db, as_of=as_of, customer_code=code, include_planned=True)
    account = statement(db, customer_code=code, as_of=as_of)
    hold = holds_store.open_hold(conn, int(customer["id"]))
    credit = receipts.credit_balance_cents(conn, int(customer["id"]))
    scored = next(
        (row for row in risk_scores(db, as_of=as_of)["accounts"] if row["customer"] == code),
        None,
    )
    return {
        "customer": code,
        "name": customer["name"],
        "as_of": as_of,
        "segment": str(customer["segment"] or ""),
        "credit_limit": exposure_row.get("credit_limit", "0.00"),
        "outstanding": exposure_row.get("outstanding", "0.00"),
        "outstanding_cents": int(exposure_row.get("outstanding_cents", 0)),
        "headroom": exposure_row.get("headroom", "0.00"),
        "over_limit": bool(exposure_row.get("over_limit", False)),
        "late": _late(ageing_row),
        "oldest_days_late": int(run["customers"][0]["oldest_days_late"]) if run["count"] else 0,
        "action": run["customers"][0]["action"] if run["count"] else "nothing to chase",
        "promised": format_cents(int(promises["by_customer"][0]["amount_cents"]))
        if promises["by_customer"]
        else "0.00",
        "promises_standing": int(promises["by_customer"][0]["standing"])
        if promises["by_customer"]
        else 0,
        "plans": plans,
        "plans_count": len(plans),
        "on_plan": format_cents(
            sum(int(plan["total_cents"]) - int(plan["paid_cents"]) for plan in plans)
        ),
        "cheques": cheques["cheques"],
        "cheques_value": format_cents(sum(int(row["amount_cents"]) for row in cheques["cheques"])),
        "cheques_held": cheques["held"],
        "cheques_overdue": cheques["overdue"],
        "shortfalls": gaps,
        "shortfall": format_cents(sum(int(row["uncovered_cents"]) for row in gaps)),
        "held_account": hold is not None,
        "hold_since": None if hold is None else hold["placed_on"],
        "hold_reason": "" if hold is None else hold["reason"],
        "credit": format_cents(credit),
        "credit_cents": credit,
        "risk_score": 0.0 if scored is None else float(scored["score"]),
        "risk_reason": "not scored" if scored is None else str(scored["reason"]),
        "disputed": account["disputed"],
        "ageing": account["ageing"],
        "invoices": account["invoices"],
    }


def _first(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The one row for this account, or an empty one when the report skipped it."""
    return dict(rows[0]) if rows else {}


def _late(ageing_row: dict[str, Any]) -> str:
    """Everything past thirty days, which is what the desk calls late."""
    return format_cents(
        sum(int(ageing_row.get(bucket + "_cents", 0)) for bucket in ("31-60", "61-90", "90+"))
    )


__all__ = ["customer_page"]
