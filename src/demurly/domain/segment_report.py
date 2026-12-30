"""The book by segment: one page a manager can hold a trade to.

The desk's reports answer per customer, which is the right shape for chasing and
the wrong shape for a conversation about a trade. This report puts the four
figures a segment is judged on beside each other: what it owes, how late it is,
how long it takes to pay and how much of it the desk has stopped. A segment that
is small and slow is a different problem from one that is large and slow, and the
page has to show both.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import format_date, parse_date
from demurly.domain.dso import dso
from demurly.domain.held import held as held_money
from demurly.domain.money import format_cents
from demurly.domain.promises import promise_summary
from demurly.domain.receivables import ageing
from demurly.domain.segments import UNASSIGNED, segment_map
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import credit_holds as holds_store
from demurly.store import organisation
from demurly.store.db import Database


def segment_report(
    db: Database,
    *,
    as_of: str,
    days: int = 90,
    min_accounts: int = 0,
) -> dict[str, Any]:
    """What each segment owes, how late it is, how fast it pays, and what is stopped.

    ``min_accounts`` drops the segments too small to argue about, which is what a
    manager wants when the book has a long tail of one-off customers.
    """
    if days <= 0:
        raise DemurlyError(ErrorCode.INVALID_VALUE, "days must be at least one", field="days")
    if min_accounts < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, "min accounts cannot be negative", field="min_accounts"
        )
    day = parse_date(as_of, field="as_of")
    segments = segment_map(db)
    counts: dict[str, int] = {}
    for customer in organisation.list_customers(db.connection, active_only=False):
        label = segments.get(str(customer["code"]), UNASSIGNED)
        counts[label] = counts.get(label, 0) + 1
    aged = {row["segment"]: row for row in ageing(db, as_of=day.isoformat())["segments"]}
    measured = {
        row["segment"]: row for row in dso(db, as_of=day.isoformat(), days=days)["segments"]
    }
    frozen = {
        row["customer"]: int(row["amount_cents"])
        for row in held_money(db, as_of=day.isoformat())["customers"]
    }
    promise_payload = promise_summary(db, as_of=day.isoformat())
    promised: dict[str, int] = {}
    for row in promise_payload["by_customer"]:
        label = segments.get(str(row["customer"]), UNASSIGNED)
        promised[label] = promised.get(label, 0) + int(row["amount_cents"])
    late_promises: dict[str, int] = {}
    for entry in promise_payload["late"]:
        label = segments.get(str(entry["customer"]), UNASSIGNED)
        late_promises[label] = late_promises.get(label, 0) + 1
    from demurly.domain.segment_policies import segment_policies as policies

    policy_terms = {
        str(row["segment"]): int(row["payment_terms_days"]) for row in policies(db)["policies"]
    }
    with db.transaction() as conn:
        stopped = holds_store.open_hold_details(conn)
    held_by_segment: dict[str, int] = {}
    for code in stopped:
        label = segments.get(code, UNASSIGNED)
        held_by_segment[label] = held_by_segment.get(label, 0) + 1
    rows: list[dict[str, Any]] = []
    for label in sorted(set(counts) | set(aged) | set(measured)):
        if counts.get(label, 0) < min_accounts:
            continue
        aged_row = aged.get(label, {})
        measured_row = measured.get(label, {})
        disputed_cents = sum(
            amount for code, amount in frozen.items() if segments.get(code, UNASSIGNED) == label
        )
        rows.append(
            {
                "segment": label,
                "accounts": counts.get(label, 0),
                "outstanding": aged_row.get("total", "0.00"),
                "late_60": format_cents(
                    int(aged_row.get("61-90_cents", 0)) + int(aged_row.get("90+_cents", 0))
                ),
                "dso_days": measured_row.get("dso_days"),
                "promised": format_cents(promised.get(label, 0)),
                "promises_late": late_promises.get(label, 0),
                "policy_terms": policy_terms.get(label),
                "disputed": format_cents(disputed_cents),
                "stopped": held_by_segment.get(label, 0),
            }
        )
    rows.sort(key=lambda row: (-float(row["dso_days"] or 0), str(row["segment"])))
    total_outstanding = format_cents(sum(_cents(row["outstanding"]) for row in rows))
    return {
        "as_of": format_date(day),
        "days": days,
        "min_accounts": min_accounts,
        "segments": rows,
        "count": len(rows),
        "outstanding": total_outstanding,
    }


def _cents(amount: str) -> int:
    """A formatted money column back to cents, for the totals line."""
    from demurly.domain.money import parse_cents

    return parse_cents(amount, field="amount")


__all__ = ["segment_report"]
