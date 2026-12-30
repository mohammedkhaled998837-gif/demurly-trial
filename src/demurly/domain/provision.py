"""The bad-debt provision: what the ageing says the book will not collect."""

from __future__ import annotations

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
    buckets = {label: {"invoices": 0, "balance_cents": 0} for _low, _high, label in AGE_BUCKETS}
    by_customer: dict[str, dict[str, Any]] = {}
    total_balance = 0
    for invoice in reports.open_invoices_with_paid(db.connection, as_of=day.isoformat()):
        due = outstanding_cents(invoice)
        if due <= 0:
            continue
        code = str(invoice["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        if due < min_amount_cents:
            continue
        late = max(0, days_between(parse_date(invoice["due_on"], field="due_on"), day))
        label = _bucket_for(late)
        buckets[label]["invoices"] = int(buckets[label]["invoices"]) + 1
        buckets[label]["balance_cents"] = int(buckets[label]["balance_cents"]) + due
        total_balance += due
        customer = by_customer.setdefault(
            code,
            {
                "customer": code,
                "balance_cents": 0,
                "provision_cents": 0,
            },
        )
        customer["balance_cents"] = int(customer["balance_cents"]) + due
        customer["provision_cents"] = int(customer["provision_cents"]) + round(
            due * _rate_for(label, shares) / 100
        )
    rows = []
    total_provision = 0
    for (_low, _high, label), share in zip(AGE_BUCKETS, shares, strict=True):
        balance = int(buckets[label]["balance_cents"])
        amount = round(balance * share / 100)
        total_provision += amount
        rows.append(
            {
                "bucket": label,
                "invoices": int(buckets[label]["invoices"]),
                "balance_cents": balance,
                "balance": format_cents(balance),
                "rate_pct": share,
                "provision_cents": amount,
                "provision": format_cents(amount),
            }
        )
    customers = sorted(by_customer.values(), key=lambda row: -int(row["provision_cents"]))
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


def bucket_shares() -> dict[str, float]:
    """The default loss share for each ageing bucket, keyed by the bucket label."""
    return {
        label: share for (_low, _high, label), share in zip(AGE_BUCKETS, DEFAULT_RATES, strict=True)
    }


def _bucket_for(days_late: int) -> str:
    """The ageing bucket a lateness falls in."""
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


__all__ = ["DEFAULT_RATES", "bucket_shares", "parse_rates", "provision"]
