"""The bad-debt provision: what the ageing says the book will not collect."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from demurly.domain.balances import outstanding_cents
from demurly.domain.credit_helpers import AGE_BUCKETS
from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.money import format_cents
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import reports
from demurly.store.db import Database
from demurly.store.query import fetch_all

# The share of each ageing bucket a desk expects to lose. Conservative on purpose:
# a provision that flatters the book is the one an auditor writes back.
DEFAULT_RATES = (1.0, 5.0, 20.0, 50.0)

Allowance = dict[str, dict[str, dict[str, int]]]


def allowance(
    bills: Iterable[tuple[str, int, int]], shares: tuple[float, ...] = DEFAULT_RATES
) -> Allowance:
    """What the desk expects to lose, per customer and bucket.

    ``bills`` holds the customer, the cents owed and the days past due. A bill that is
    not due yet sits in the first bucket, because some of it will not be paid either.
    The money is rounded once per customer and bucket, so customers, buckets, segments
    and every report that shows the allowance add up to the same total.
    """
    book: Allowance = {}
    for customer, cents, late in bills:
        row = book.setdefault(customer, {}).setdefault(
            _bucket_for(late), {"invoices": 0, "balance_cents": 0, "provision_cents": 0}
        )
        row["invoices"] += 1
        row["balance_cents"] += cents
    for buckets in book.values():
        for label, row in buckets.items():
            row["provision_cents"] = round(row["balance_cents"] * _rate_for(label, shares) / 100)
    return book


def bucket_rows(book: Allowance, shares: tuple[float, ...] = DEFAULT_RATES) -> list[dict[str, Any]]:
    """The allowance per bucket over every customer in the book, empty buckets included."""
    rows = []
    for (_low, _high, label), share in zip(AGE_BUCKETS, shares, strict=True):
        held = [buckets[label] for buckets in book.values() if label in buckets]
        balance = sum(row["balance_cents"] for row in held)
        amount = sum(row["provision_cents"] for row in held)
        rows.append(
            {
                "bucket": label,
                "invoices": sum(row["invoices"] for row in held),
                "balance_cents": balance,
                "balance": format_cents(balance),
                "rate_pct": share,
                "provision_cents": amount,
                "provision": format_cents(amount),
            }
        )
    return rows


def provision(
    db: Database,
    *,
    as_of: str,
    customer_code: str | None = None,
    rates: tuple[float, ...] | None = None,
    min_amount_cents: int = 0,
) -> dict[str, Any]:
    """The allowance for doubtful debts, by ageing bucket and by customer.

    The ageing report says how late the money is; the provision says what that
    lateness is worth. Each bucket carries a share the desk expects to lose, and
    the total is the allowance that belongs against the receivables on the balance
    sheet. Rates are given oldest-last, matching the buckets, and a rate outside
    nought to a hundred is refused rather than quietly clamped.
    """
    shares = DEFAULT_RATES if rates is None else rates
    if len(shares) != len(AGE_BUCKETS):
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"a provision needs one rate per bucket ({len(AGE_BUCKETS)})",
            field="rates",
        )
    for share in shares:
        if share < 0 or share > 100:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"a provision rate is a percentage; got {share}",
                field="rates",
            )
    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    bills: list[tuple[str, int, int]] = []
    for invoice in reports.open_invoices_with_paid(db.connection, as_of=day.isoformat()):
        due = outstanding_cents(invoice)
        if due <= 0:
            continue
        code = str(invoice["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        if due < min_amount_cents:
            continue
        bills.append((code, due, days_between(parse_date(invoice["due_on"], field="due_on"), day)))
    book = allowance(bills, shares)
    rows = bucket_rows(book, shares)
    total_balance = sum(int(row["balance_cents"]) for row in rows)
    total_provision = sum(int(row["provision_cents"]) for row in rows)
    customers: list[dict[str, Any]] = [
        {
            "customer": code,
            "balance_cents": sum(row["balance_cents"] for row in buckets.values()),
            "provision_cents": sum(row["provision_cents"] for row in buckets.values()),
        }
        for code, buckets in book.items()
    ]
    customers.sort(key=lambda row: -int(row["provision_cents"]))
    segments_by_code = {
        str(row["code"]): str(row["segment"] or "unassigned")
        for row in fetch_all(db.connection, "SELECT code, segment FROM customers", {})
    }
    by_segment: dict[str, dict[str, Any]] = {}
    for row in customers:
        segment = segments_by_code.get(str(row["customer"]), "unassigned")
        bucket = by_segment.setdefault(
            segment,
            {"segment": segment, "customers": 0, "balance_cents": 0, "provision_cents": 0},
        )
        bucket["customers"] = int(bucket["customers"]) + 1
        bucket["balance_cents"] = int(bucket["balance_cents"]) + int(row["balance_cents"])
        bucket["provision_cents"] = int(bucket["provision_cents"]) + int(row["provision_cents"])
    segments = [
        {
            "segment": bucket["segment"],
            "customers": bucket["customers"],
            "balance_cents": int(bucket["balance_cents"]),
            "balance": format_cents(int(bucket["balance_cents"])),
            "provision_cents": int(bucket["provision_cents"]),
            "provision": format_cents(int(bucket["provision_cents"])),
        }
        for bucket in sorted(by_segment.values(), key=lambda item: -int(item["provision_cents"]))
    ]
    for row in customers:
        row["balance"] = format_cents(int(row["balance_cents"]))
        row["provision"] = format_cents(int(row["provision_cents"]))
    return {
        "as_of": format_date(day),
        "customer": wanted,
        "rates": list(shares),
        "min_amount": format_cents(min_amount_cents),
        "buckets": rows,
        "customers": customers,
        "by_segment": segments,
        "balance_cents": total_balance,
        "balance": format_cents(total_balance),
        "provision_cents": total_provision,
        "provision": format_cents(total_provision),
    }


def _bucket_for(days_late: int) -> str:
    """The ageing bucket a lateness falls in, the first one for a bill not due yet."""
    days_late = max(0, days_late)
    for low, high, label in AGE_BUCKETS:
        if days_late >= low and (high is None or days_late <= high):
            return label
    return AGE_BUCKETS[-1][2]


def _rate_for(label: str, shares: tuple[float, ...]) -> float:
    """The share of loss for one bucket label."""
    for (_low, _high, name), share in zip(AGE_BUCKETS, shares, strict=True):
        if name == label:
            return share
    return 0.0


def parse_rates(raw: str) -> tuple[float, ...]:
    """Read the four provision rates from one comma-separated flag."""
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    if len(parts) != len(AGE_BUCKETS):
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"give one rate per bucket ({len(AGE_BUCKETS)}), separated by commas; got {raw!r}",
            field="rates",
        )
    try:
        return tuple(float(part) for part in parts)
    except ValueError as exc:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, f"a rate has to be a number; got {raw!r}", field="rates"
        ) from exc


__all__ = ["DEFAULT_RATES", "allowance", "bucket_rows", "parse_rates", "provision"]
