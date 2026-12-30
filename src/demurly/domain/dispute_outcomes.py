"""How the desk's disputes end, and how long they take to end.

An open-dispute report says what is frozen today. The question a manager asks is
different: of the charges the desk defended, how many did it win, how much did it
give away when it lost, and how long did the customer keep the money before
anybody decided. A desk that wins most disputes but takes four months to decide
them is still a desk that collects late.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.money import format_cents, parse_cents
from demurly.specs.enums import DisputeStatus
from demurly.store import disputes as disputes_store
from demurly.store.db import Database


def dispute_outcomes(
    db: Database,
    *,
    since: str | None = None,
    customer_code: str | None = None,
) -> dict[str, Any]:
    """Decided disputes by outcome, with the money at stake and the days taken.

    The days-to-decide is measured from the day the dispute was opened to the day
    it was decided, and only over the disputes that were decided: an open one has
    no answer yet and counting it as a slow one would make the desk look worse
    than the record says.
    """
    start = None if since is None else parse_date(since, field="since").isoformat()
    rows = disputes_store.list_disputes(db.connection, customer_code=customer_code)
    decided = [row for row in rows if str(row["status"]) != DisputeStatus.OPEN.value]
    if start is not None:
        decided = [row for row in decided if str(row["decided_on"] or "") >= start]
    outcomes: dict[str, dict[str, Any]] = {}
    by_customer: dict[str, dict[str, Any]] = {}
    by_actor: dict[str, dict[str, Any]] = {}
    by_carrier: dict[str, dict[str, Any]] = {}
    days_total = 0
    days_count = 0
    disputes = []
    for row in decided:
        status = str(row["status"])
        amount = int(row["amount_cents"])
        waived = int(row["waiver_cents"] or 0)
        opened = str(row["opened_on"])
        closed = str(row["decided_on"])
        days = days_between(
            parse_date(opened, field="opened_on"), parse_date(closed, field="decided_on")
        )
        days_total += days
        days_count += 1
        bucket = outcomes.setdefault(
            status, {"outcome": status, "disputes": 0, "amount_cents": 0, "waived_cents": 0}
        )
        bucket["disputes"] = int(bucket["disputes"]) + 1
        bucket["amount_cents"] = int(bucket["amount_cents"]) + amount
        bucket["waived_cents"] = int(bucket["waived_cents"]) + waived
        code = str(row["customer_code"])
        account = by_customer.setdefault(
            code,
            {"customer": code, "disputes": 0, "upheld": 0, "rejected": 0, "waived_cents": 0},
        )
        account["disputes"] = int(account["disputes"]) + 1
        if status == DisputeStatus.UPHELD.value:
            account["upheld"] = int(account["upheld"]) + 1
        elif status == DisputeStatus.REJECTED.value:
            account["rejected"] = int(account["rejected"]) + 1
        account["waived_cents"] = int(account["waived_cents"]) + waived
        carrier = str(row["carrier_code"] or "").strip() or "carrier not recorded"
        carrier_bucket = by_carrier.setdefault(
            carrier, {"carrier": carrier, "disputes": 0, "upheld": 0, "waived_cents": 0}
        )
        carrier_bucket["disputes"] = int(carrier_bucket["disputes"]) + 1
        if status == DisputeStatus.UPHELD.value:
            carrier_bucket["upheld"] = int(carrier_bucket["upheld"]) + 1
        carrier_bucket["waived_cents"] = int(carrier_bucket["waived_cents"]) + waived
        decider = str(row["decided_by"] or "").strip() or "not recorded"
        actor_bucket = by_actor.setdefault(
            decider, {"decided_by": decider, "disputes": 0, "upheld": 0, "waived_cents": 0}
        )
        actor_bucket["disputes"] = int(actor_bucket["disputes"]) + 1
        if status == DisputeStatus.UPHELD.value:
            actor_bucket["upheld"] = int(actor_bucket["upheld"]) + 1
        actor_bucket["waived_cents"] = int(actor_bucket["waived_cents"]) + waived
        disputes.append(
            {
                "dispute": int(row["id"]),
                "customer": code,
                "container": row["container_number"],
                "kind": row["charge_kind"],
                "status": status,
                "opened_on": opened,
                "decided_on": closed,
                "days": days,
                "amount": format_cents(amount),
                "waived": format_cents(waived),
            }
        )
    by_month: dict[str, dict[str, Any]] = {}
    for entry in disputes:
        month = str(entry["opened_on"])[:7]
        bucket = by_month.setdefault(
            month, {"month": month, "disputes": 0, "upheld": 0, "waived_cents": 0}
        )
        bucket["disputes"] = int(bucket["disputes"]) + 1
        if entry["status"] == DisputeStatus.UPHELD.value:
            bucket["upheld"] = int(bucket["upheld"]) + 1
        bucket["waived_cents"] = int(bucket["waived_cents"]) + int(
            parse_cents(str(entry["waived"]), field="waived")
        )
    months = [
        {
            "month": bucket["month"],
            "disputes": bucket["disputes"],
            "upheld": bucket["upheld"],
            "upheld_share": round(100.0 * int(bucket["upheld"]) / int(bucket["disputes"]), 1)
            if int(bucket["disputes"])
            else 0.0,
            "waived": format_cents(int(bucket["waived_cents"])),
        }
        for bucket in sorted(by_month.values(), key=lambda item: str(item["month"]))
    ]
    outcome_rows = [
        {
            "outcome": bucket["outcome"],
            "disputes": bucket["disputes"],
            "amount": format_cents(int(bucket["amount_cents"])),
            "waived": format_cents(int(bucket["waived_cents"])),
            "waived_cents": int(bucket["waived_cents"]),
        }
        for bucket in outcomes.values()
    ]
    outcome_rows.sort(key=lambda row: -int(row["disputes"]))
    accounts = [
        {
            "customer": bucket["customer"],
            "disputes": bucket["disputes"],
            "upheld": bucket["upheld"],
            "rejected": bucket["rejected"],
            "waived": format_cents(int(bucket["waived_cents"])),
        }
        for bucket in by_customer.values()
    ]
    accounts.sort(key=lambda row: (-int(row["upheld"]), -int(row["disputes"])))
    actors = [
        {
            "decided_by": bucket["decided_by"],
            "disputes": bucket["disputes"],
            "upheld": bucket["upheld"],
            "upheld_share": round(100.0 * int(bucket["upheld"]) / int(bucket["disputes"]), 1)
            if int(bucket["disputes"])
            else 0.0,
            "waived": format_cents(int(bucket["waived_cents"])),
        }
        for bucket in by_actor.values()
    ]
    actors.sort(key=lambda row: (-int(row["disputes"]), -int(row["upheld"])))
    carriers = [
        {
            "carrier": bucket["carrier"],
            "disputes": bucket["disputes"],
            "upheld": bucket["upheld"],
            "waived": format_cents(int(bucket["waived_cents"])),
        }
        for bucket in by_carrier.values()
    ]
    carriers.sort(key=lambda row: (-int(row["disputes"]), -int(row["upheld"])))
    open_count = len(rows) - len(decided)
    return {
        "since": start,
        "customer": None if customer_code is None else customer_code.upper(),
        "disputes": disputes,
        "count": len(disputes),
        "open": open_count,
        "by_outcome": outcome_rows,
        "by_customer": accounts,
        "by_actor": actors,
        "by_carrier": carriers,
        "by_month": months,
        "waived": format_cents(sum(int(row["waived_cents"]) for row in outcome_rows)),
        "waived_cents": sum(int(row["waived_cents"]) for row in outcome_rows),
        "average_days": round(days_total / days_count, 1) if days_count else 0.0,
        "as_of": format_date(parse_date(disputes[-1]["decided_on"], field="decided_on"))
        if disputes
        else None,
    }


__all__ = ["dispute_outcomes"]
