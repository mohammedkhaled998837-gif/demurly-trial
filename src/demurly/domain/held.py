"""Money a dispute is holding back: billing a customer has frozen until it is decided."""

from __future__ import annotations

from typing import Any

from demurly.domain.credit_helpers import AGE_BUCKETS
from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.disputes import open_disputes
from demurly.domain.money import format_cents
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def held(
    db: Database,
    *,
    as_of: str,
    customer_code: str | None = None,
    min_days: int = 0,
    min_amount_cents: int = 0,
    since: str | None = None,
    top: int | None = None,
) -> dict[str, Any]:
    """The money open disputes are keeping off the ledger, per customer.

    A disputed period is frozen: the desk cannot bill it and cannot write it off
    until someone decides. That money is not overdue and it is not unbilled, so
    neither report shows it; this one does. ``min_days`` keeps only the disputes
    that have waited at least that long, which is how a manager finds the ones
    nobody is working on. ``min_amount_cents`` drops the small ones, so a manager
    reading the list sees the money that matters rather than the noise.
    """
    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    if min_days < 0:
        raise DemurlyError(ErrorCode.INVALID_VALUE, "min_days cannot be negative", field="min_days")
    if min_amount_cents < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, "min_amount cannot be negative", field="min_amount"
        )
    opened_after = None if since is None else parse_date(since, field="since").isoformat()
    rows = []
    for row in open_disputes(db, customer_code=wanted, opened_on_or_after=opened_after):
        if row["period_status"] == "void":
            # A voided period is not owed at all, so a dispute on it holds nothing.
            continue
        waited = days_between(parse_date(row["opened_on"], field="opened_on"), day)
        # A dispute cannot hold money before it was opened, so a report dated
        # earlier than the dispute leaves it out rather than counting it as new.
        if waited < 0 or waited < min_days:
            continue
        if int(row["amount_cents"] or 0) < min_amount_cents:
            continue
        rows.append(
            {
                "id": int(row["id"]),
                "container": row["container_number"],
                "customer": row["customer_code"],
                "charge_kind": row["charge_kind"],
                "opened_on": row["opened_on"],
                "days_open": waited,
                "amount_cents": int(row["amount_cents"] or 0),
                "amount": format_cents(int(row["amount_cents"] or 0)),
            }
        )
    rows.sort(key=lambda item: (-item["amount_cents"], item["id"]))
    listed = rows if top is None else rows[: max(0, top)]
    per_customer: dict[str, dict[str, Any]] = {}
    for item in listed:
        bucket = per_customer.setdefault(
            item["customer"],
            {
                "customer": item["customer"],
                "disputes": 0,
                "amount_cents": 0,
                "oldest_days": 0,
            },
        )
        bucket["disputes"] = int(bucket["disputes"]) + 1
        bucket["amount_cents"] = int(bucket["amount_cents"]) + int(item["amount_cents"])
        bucket["oldest_days"] = max(int(bucket["oldest_days"]), int(item["days_open"]))
    customers = sorted(per_customer.values(), key=lambda row: -int(row["amount_cents"]))
    buckets = _buckets(rows)
    kinds = _kinds(rows)
    for row in customers:
        row["amount"] = format_cents(int(row["amount_cents"]))
    total = sum(int(row["amount_cents"]) for row in customers)
    return {
        "as_of": format_date(day),
        "customer": wanted,
        "min_days": min_days,
        "min_amount": format_cents(min_amount_cents),
        "since": opened_after,
        "top": top,
        "customers": customers,
        "buckets": buckets,
        "kinds": kinds,
        "disputes": listed,
        "held_cents": total,
        "held": format_cents(total),
    }


def _buckets(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """How long the frozen money has been waiting, in the ageing buckets.

    A desk that knows half its frozen money is past ninety days can decide whether
    the dispute or the customer is the problem.
    """
    out: list[dict[str, Any]] = []
    for low, high, label in AGE_BUCKETS:
        inside = [
            item
            for item in rows
            if item["days_open"] >= low and (high is None or item["days_open"] <= high)
        ]
        total = sum(int(item["amount_cents"]) for item in inside)
        out.append(
            {
                "bucket": label,
                "disputes": len(inside),
                "amount_cents": total,
                "amount": format_cents(total),
            }
        )
    return out


def _kinds(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The frozen money per charge kind: demurrage is one argument, detention another."""
    totals: dict[str, int] = {}
    counts: dict[str, int] = {}
    for item in rows:
        kind = str(item["charge_kind"])
        totals[kind] = totals.get(kind, 0) + int(item["amount_cents"])
        counts[kind] = counts.get(kind, 0) + 1
    return [
        {
            "charge_kind": kind,
            "disputes": counts[kind],
            "amount_cents": totals[kind],
            "amount": format_cents(totals[kind]),
        }
        for kind in sorted(totals)
    ]


__all__ = ["held"]
