"""The dunning run: who gets a reminder, who gets a letter, and who gets stopped.

Ageing says how late the money is and the call list says who to ring today. A
dunning run is the step after both: it decides what the desk actually sends, in
the order the money is at risk, and it says what each customer was already asked
so nobody is chased twice in a week by two different people.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.credits import unused_money
from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.exposure import overdue
from demurly.domain.money import format_cents
from demurly.domain.promises import promise_summary
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import credit_holds as holds_store
from demurly.store import instalments as plans_store
from demurly.store import promise_chases as chases_store
from demurly.store.db import Database

# What the desk sends at each age, in the words a controller would use.
ACTIONS: tuple[tuple[str, int], ...] = (
    ("escalate: letter and a stop", 90),
    ("letter", 61),
    ("call", 31),
    ("reminder", 1),
)


def dunning(
    db: Database,
    *,
    as_of: str,
    min_days: int = 1,
    customer_code: str | None = None,
    include_stopped: bool = True,
    quiet_days: int = 0,
    include_planned: bool = False,
) -> dict[str, Any]:
    """The dunning run, one line per customer, worst first.

    ``quiet_days`` drops the customers chased more recently than that, which is
    what stops a second controller sending a letter the day after the first one
    rang. A stopped account is included by default because a stop is not a
    settlement: the money is still owed and somebody still has to ask for it.

    An invoice on a plan the customer is keeping is left out unless
    ``include_planned`` is set. The plan is the answer to "when will this be
    paid", and a letter asking for it the week after the agreement was signed is
    how a desk teaches a customer that its word means nothing. A plan with a part
    already past its date is a different matter: that one stays in the run.
    """
    if min_days < 0:
        raise DemurlyError(ErrorCode.INVALID_VALUE, "min_days cannot be negative", field="min_days")
    if quiet_days < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, "quiet_days cannot be negative", field="quiet_days"
        )
    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    invoices = overdue(db, as_of=day.isoformat(), customer_code=wanted, min_days=min_days)[
        "invoices"
    ]
    promised = {
        str(row["customer"]): row
        for row in promise_summary(db, as_of=day.isoformat(), customer_code=wanted)["by_customer"]
    }
    with db.transaction() as conn:
        stopped = holds_store.open_hold_details(conn)
        last_chase = chases_store.last_chase_by_promise(conn)
        promises_by_customer = _promises_by_customer(conn, wanted)
        plans = plans_store.plan_status_by_invoice(conn, as_of=day.isoformat())
    kept_plans: list[dict[str, Any]] = []
    if not include_planned:
        kept: list[dict[str, Any]] = []
        for invoice in invoices:
            plan = plans.get(str(invoice["number"]))
            if plan is None or int(plan["slipped_cents"]) > 0:
                kept.append(invoice)
            else:
                kept_plans.append(
                    {
                        "customer": invoice["customer_code"],
                        "number": invoice["number"],
                        "outstanding": invoice["outstanding"],
                        "plan": plan["plan_id"],
                        "next_due": plan["next_due"],
                    }
                )
        invoices = kept
    per_customer: dict[str, dict[str, Any]] = {}
    for invoice in invoices:
        code = str(invoice["customer_code"])
        bucket = per_customer.setdefault(
            code,
            {
                "customer": code,
                "invoices": 0,
                "outstanding_cents": 0,
                "oldest_days_late": 0,
                "invoices_list": [],
            },
        )
        bucket["invoices"] = int(bucket["invoices"]) + 1
        bucket["outstanding_cents"] = int(bucket["outstanding_cents"]) + _cents(
            invoice["outstanding"]
        )
        bucket["oldest_days_late"] = max(int(bucket["oldest_days_late"]), int(invoice["days_late"]))
        bucket["invoices_list"].append(
            {
                "number": invoice["number"],
                "outstanding": invoice["outstanding"],
                "days_late": invoice["days_late"],
            }
        )
    rows: list[dict[str, Any]] = []
    for code in sorted(per_customer):
        bucket = per_customer[code]
        held_account = code in stopped
        if held_account and not include_stopped:
            continue
        chased_on = _last_chase(promises_by_customer.get(code, ()), last_chase)
        since = (
            None
            if chased_on is None
            else days_between(parse_date(chased_on, field="chased_on"), day)
        )
        if quiet_days and since is not None and since < quiet_days:
            continue
        outstanding = int(bucket["outstanding_cents"])
        rows.append(
            {
                "customer": code,
                "invoices": int(bucket["invoices"]),
                "outstanding_cents": outstanding,
                "outstanding": format_cents(outstanding),
                "oldest_days_late": int(bucket["oldest_days_late"]),
                "action": _action(int(bucket["oldest_days_late"]), stopped=held_account),
                "stopped": held_account,
                "promised": format_cents(int(promised.get(code, {}).get("amount_cents", 0))),
                "last_chased_on": chased_on,
                "days_since_chase": since,
                "invoices_list": bucket["invoices_list"],
            }
        )
    rows.sort(key=lambda row: (-int(row["oldest_days_late"]), -int(row["outstanding_cents"])))
    from demurly.domain.segments import roll_up, segment_map

    by_segment = roll_up(
        rows, segments=segment_map(db), cents_keys=("outstanding_cents",), count_key="invoices"
    )
    counts: dict[str, int] = {}
    for row in rows:
        counts[str(row["action"])] = counts.get(str(row["action"]), 0) + 1
    unused = unused_money(
        db.connection, as_of=day.isoformat(), owing={str(row["customer"]) for row in rows}
    )
    held = {row["customer"]: row["on_account"] for row in unused}
    for row in rows:
        row["on_account"] = held.get(row["customer"], format_cents(0))
    return {
        "as_of": format_date(day),
        "on_account": unused,
        "min_days": min_days,
        "quiet_days": quiet_days,
        "customer": wanted,
        "include_stopped": include_stopped,
        "include_planned": include_planned,
        "kept_plans": kept_plans,
        "on_plan_cents": sum(_cents(row["outstanding"]) for row in kept_plans),
        "on_plan": format_cents(sum(_cents(row["outstanding"]) for row in kept_plans)),
        "customers": rows,
        "count": len(rows),
        "outstanding_cents": sum(int(row["outstanding_cents"]) for row in rows),
        "outstanding": format_cents(sum(int(row["outstanding_cents"]) for row in rows)),
        "by_segment": by_segment,
        "actions": [{"action": name, "customers": counts.get(name, 0)} for name, _ in ACTIONS],
    }


def _action(oldest_days_late: int, *, stopped: bool) -> str:
    """What the desk sends, from the age of the oldest unpaid invoice."""
    if stopped:
        return "escalate: letter and a stop"
    for name, floor in ACTIONS:
        if oldest_days_late >= floor:
            return name
    return "reminder"


def _cents(amount: str) -> int:
    """A formatted money column back to cents, for the totals."""
    from demurly.domain.money import parse_cents

    return parse_cents(amount, field="amount")


def _promises_by_customer(conn: Any, customer_code: str | None) -> dict[str, list[int]]:
    """The promise ids each customer has made, so a chase can be dated to them."""
    from demurly.store import promises as promises_store

    out: dict[str, list[int]] = {}
    for row in promises_store.list_promises(conn, customer_code=customer_code):
        out.setdefault(str(row["customer_code"]), []).append(int(row["id"]))
    return out


def _last_chase(promise_ids: Any, last_chase: dict[int, str]) -> str | None:
    """The most recent chase recorded against any of this customer's promises."""
    dates = [last_chase[promise_id] for promise_id in promise_ids if promise_id in last_chase]
    return max(dates) if dates else None


__all__ = ["ACTIONS", "dunning"]
