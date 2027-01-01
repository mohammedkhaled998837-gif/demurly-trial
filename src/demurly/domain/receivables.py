"""Receivables reporting: what is unbilled, how old it is, and what is barred.

These reports answer one question a credit controller asks every morning: what
have we earned that we have not billed, and how long have we got.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.balances import outstanding_cents
from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.money import format_cents
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import operations_reports, reports
from demurly.store.db import Database


def ageing_buckets(boundaries: tuple[int, ...] = (30, 60, 90)) -> tuple[tuple[str, int, int], ...]:
    """Ageing bands from the days a desk cares about, as (label, low, high).

    A depot that chases at 15 days and a carrier that chases at 45 do not share a
    report. The bands are built from the boundaries given, and a boundary list
    that is not strictly increasing is refused rather than silently sorted.
    """
    if not boundaries:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, "give at least one ageing boundary", field="buckets"
        )
    if list(boundaries) != sorted(set(boundaries)) or boundaries[0] < 1:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"ageing boundaries must be positive and increasing; got {boundaries}",
            field="buckets",
        )
    bands: list[tuple[str, int, int]] = []
    low = 1
    for boundary in boundaries:
        bands.append((f"{low}-{boundary}", low, boundary))
        low = boundary + 1
    bands.append((f"{boundaries[-1]}+", low, 10_000))
    return tuple(bands)


def _matches(customer: str, wanted: str | None) -> bool:
    """Whether a customer code is the one the report was asked about."""
    return wanted is None or customer.upper() == wanted


def ageing(
    db: Database,
    *,
    as_of: str,
    boundaries: tuple[int, ...] = (30, 60, 90),
    customer_code: str | None = None,
    min_amount_cents: int = 0,
) -> dict[str, Any]:
    """Outstanding money per customer, bucketed by days past the due date.

    With ``customer_code`` the report answers for one account only, which is what
    a controller chasing a single customer asks for.
    """
    day = parse_date(as_of, field="as_of")
    bands = (("current", -10_000, 0), *ageing_buckets(boundaries))
    rows = reports.open_invoices_with_paid(db.connection, as_of=day.isoformat())
    wanted = None if customer_code is None else customer_code.strip().upper()
    buckets: dict[str, dict[str, int]] = {}
    for row in rows:
        outstanding = outstanding_cents(row)
        if outstanding <= 0:
            continue
        late = days_between(parse_date(row["due_on"], field="due_on"), day)
        label = _bucket_for(late, bands)
        customer = str(row["customer_code"])
        if not _matches(customer, wanted):
            continue
        bucket = buckets.setdefault(customer, {name: 0 for name, _, _ in bands})
        bucket[label] += outstanding
        bucket["total"] = bucket.get("total", 0) + outstanding
    result = []
    for customer in sorted(buckets):
        entry = buckets[customer]
        if int(entry.get("total", 0)) < min_amount_cents:
            continue
        result.append(
            {
                "customer_code": customer,
                **{name: format_cents(entry.get(name, 0)) for name, _, _ in bands},
                **{f"{name}_cents": entry.get(name, 0) for name, _, _ in bands},
                "total": format_cents(entry.get("total", 0)),
                "total_cents": entry.get("total", 0),
            }
        )
    return {
        "as_of": format_date(day),
        "min_amount": format_cents(min_amount_cents),
        "provision": _provision_overlay(result, bands),
        "buckets": [name for name, _, _ in bands],
        "customers": result,
        "segments": _segment_rows(db, result, bands),
    }


def _segment_rows(
    db: Database, customers: list[dict[str, Any]], bands: tuple[tuple[str, int, int], ...]
) -> list[dict[str, Any]]:
    """The same buckets rolled up by customer segment, through the shared rollup.

    A book can look healthy in total and still be carrying one segment that never
    pays on time; the rollup is what turns the ageing from a list of accounts into
    a question about a trade. Accounts with no segment are counted as unassigned,
    so the segments add up to the book.
    """
    from demurly.domain.segments import roll_up, segment_map

    rows = roll_up(
        [
            {
                "customer": row["customer_code"],
                **{f"{name}_cents": int(row.get(f"{name}_cents", 0)) for name, _, _ in bands},
                "total_cents": int(row.get("total_cents", 0)),
            }
            for row in customers
        ],
        segments=segment_map(db),
        cents_keys=tuple([f"{name}_cents" for name, _, _ in bands] + ["total_cents"]),
    )
    for row in rows:
        row["segment"] = row.pop("segment")
    return rows


def _provision_overlay(
    customers: list[dict[str, Any]], bands: tuple[tuple[str, int, int], ...]
) -> dict[str, Any]:
    """The doubtful-debt allowance the same buckets support, beside the ageing.

    The ageing says how late the money is; the allowance says what that lateness
    is worth. They belong on one page because the second is only an argument about
    the first, and a controller reading the buckets should not have to run another
    report to see the number that follows from them.
    """
    from demurly.domain.provision import bucket_shares

    shares = bucket_shares()
    total_balance = 0
    total_provision = 0
    rows = []
    for name, _low, _high in bands:
        share = shares.get(name, 0.0)
        balance = sum(int(row.get(name + "_cents", 0)) for row in customers)
        amount = round(balance * share / 100)
        total_balance += balance
        total_provision += amount
        rows.append(
            {
                "bucket": name,
                "rate_pct": share,
                "balance": format_cents(balance),
                "provision": format_cents(amount),
            }
        )
    return {
        "buckets": rows,
        "balance": format_cents(total_balance),
        "provision": format_cents(total_provision),
    }


def _unbilled_by_segment(
    db: Database,
    *,
    rows: list[dict[str, Any]],
    wanted: str | None,
    min_amount_cents: int,
) -> list[dict[str, Any]]:
    """Unbilled money per segment: work done and not yet invoiced, by trade.

    An unbilled balance is cash the desk has earned and not asked for, so a
    segment carrying a large one is a month-end run that has to happen before the
    month closes rather than after.
    """
    from demurly.domain.segments import roll_up, segment_map

    kept = [
        {
            "customer": row["customer_code"],
            "unbilled_cents": int(row["unbilled_cents"] or 0),
            "billed_cents": int(row["amount_cents"] or 0),
        }
        for row in rows
        if _matches(str(row["customer_code"]), wanted)
        and int(row["unbilled_cents"] or 0) >= min_amount_cents
    ]
    rolled = roll_up(kept, segments=segment_map(db), cents_keys=("unbilled_cents", "billed_cents"))
    rolled.sort(key=lambda row: -int(row["unbilled_cents"]))
    return rolled


def _cents(amount: str) -> int:
    """A formatted money column back to cents, for a rollup."""
    from demurly.domain.money import parse_cents

    return parse_cents(amount, field="amount")


def _bucket_for(days_late: int, bands: tuple[tuple[str, int, int], ...]) -> str:
    for name, low, high in bands:
        if low <= days_late <= high:
            return name
    return bands[-1][0]


def time_bar(
    db: Database,
    *,
    as_of: str,
    customer_code: str | None = None,
    closing_within: int | None = None,
) -> dict[str, Any]:
    """Unbilled periods by how much of the customer's claim window is left.

    A demurrage claim raised after the window has closed is a claim the carrier
    has agreed to lose, so the days left are the deadline a desk actually works
    to. Customers with no window are reported separately rather than as "zero
    days left", which would read as an emergency. ``closing_within`` also lists
    the claims whose window shuts in the next that many days, which is the list a
    desk works this week.
    """
    from demurly.store import organisation

    conn = db.connection
    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    windows = {
        str(row["code"]): int(row["claim_window_days"])
        for row in organisation.list_customers(conn, active_only=False)
    }
    rows = reports.billable_periods_for_customer_all(conn)
    inside: list[dict[str, Any]] = []
    barred: list[dict[str, Any]] = []
    for row in rows:
        customer = str(row["customer_code"])
        if not _matches(customer, wanted):
            continue
        window = windows.get(customer, 0)
        age = days_between(parse_date(row["end_on"], field="end_on"), day)
        entry = {
            "customer": customer,
            "period_id": int(row["id"]),
            "container": row["container_number"],
            "charge_kind": row["charge_kind"],
            "closed_on": row["end_on"],
            "days_since_close": age,
            "claim_window_days": window,
            "days_left": None if window == 0 else window - age,
            "amount": format_cents(int(row["amount_cents"])),
        }
        if window == 0:
            inside.append(entry)
        elif age > window:
            barred.append(entry)
        else:
            inside.append(entry)
    inside.sort(key=lambda item: (item["days_left"] is None, item["days_left"] or 0))
    barred.sort(key=lambda item: item["days_since_close"], reverse=True)
    from demurly.domain.segments import roll_up, segment_map

    claimable = inside + barred
    return {
        "as_of": format_date(day),
        "customer": wanted,
        "closing_within": closing_within,
        "by_segment": roll_up(
            [
                {"customer": item["customer"], "amount_cents": _cents(item["amount"])}
                for item in claimable
            ],
            segments=segment_map(db),
            cents_keys=("amount_cents",),
        ),
        "open": inside,
        "barred": barred,
        "closing_soon": [
            item
            for item in inside
            if item["days_left"] is not None
            and item["days_left"] <= (14 if closing_within is None else closing_within)
        ],
    }


def unbilled(
    db: Database, *, customer_code: str | None = None, min_amount_cents: int = 0
) -> dict[str, Any]:
    """Periods that are closed and still waiting for an invoice, per customer.

    With ``customer_code`` the report answers for one account, which is what a
    desk asks when a customer disputes why a charge was never billed.
    ``min_amount_cents`` drops the accounts whose unbilled money is too small to
    chase, so a month-end run starts with the ones worth an invoice.
    """
    rows = operations_reports.period_totals_by_customer(db.connection)
    wanted = None if customer_code is None else customer_code.strip().upper()
    return {
        "customers": [
            {
                "customer_code": row["customer_code"],
                "periods": int(row["periods"]),
                "billed": format_cents(int(row["amount_cents"] or 0)),
                "invoiced": format_cents(int(row["invoiced_cents"] or 0)),
                "unbilled": format_cents(int(row["unbilled_cents"] or 0)),
                "waived": format_cents(int(row["waived_cents"] or 0)),
            }
            for row in rows
            if _matches(str(row["customer_code"]), wanted)
            and int(row["unbilled_cents"] or 0) >= min_amount_cents
        ],
        "by_kind": [
            {
                "kind": row["kind"],
                "periods": int(row["periods"]),
                "unbilled": format_cents(int(row["unbilled_cents"] or 0)),
                "invoiced": format_cents(int(row["invoiced_cents"] or 0)),
            }
            for row in operations_reports.unbilled_by_kind(db.connection, wanted)
        ],
        "by_segment": _unbilled_by_segment(
            db, rows=rows, wanted=wanted, min_amount_cents=min_amount_cents
        ),
        "customer": wanted,
        "min_amount": format_cents(min_amount_cents),
    }


def late_against_terms(
    db: Database,
    *,
    as_of: str,
    min_days: int = 0,
    customer_code: str | None = None,
) -> dict[str, Any]:
    """Outstanding money measured against each account's own payment terms.

    An ageing report reads every account on the same clock: forty days late is
    alarming on thirty day terms and ordinary on sixty. Measuring the days past the
    due date against the terms the account trades on is how the desk tells a slow
    payer from a customer who is simply on longer terms.
    """
    from demurly.store import organisation

    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    terms = {
        str(row["code"]).upper(): int(row["payment_terms_days"] or 0)
        for row in organisation.list_customers(db.connection, active_only=False)
    }
    oldest: dict[str, int] = {}
    owed: dict[str, int] = {}
    for row in reports.open_invoices_with_paid(db.connection, as_of=day.isoformat()):
        outstanding = outstanding_cents(row)
        if outstanding <= 0:
            continue
        code = str(row["customer_code"])
        if not _matches(code, wanted):
            continue
        late = max(0, days_between(parse_date(row["due_on"], field="due_on"), day))
        oldest[code] = max(oldest.get(code, 0), late)
        owed[code] = owed.get(code, 0) + outstanding
    accounts: list[dict[str, Any]] = []
    for code, outstanding in owed.items():
        allowed = terms.get(code.upper(), 0)
        late = oldest.get(code, 0)
        over = max(0, late - allowed)
        if over < min_days:
            continue
        accounts.append(
            {
                "customer": code,
                "terms_days": allowed,
                "oldest_days_late": late,
                "days_over_terms": over,
                "outstanding_cents": outstanding,
                "outstanding": format_cents(outstanding),
                "reading": "within its terms" if over == 0 else f"{over} days past its terms",
            }
        )
    accounts.sort(key=lambda row: (-int(row["days_over_terms"]), -int(row["outstanding_cents"])))
    segments = _late_by_segment(db, accounts)
    return {
        "as_of": format_date(day),
        "customer": wanted,
        "accounts": accounts,
        "count": len(accounts),
        "over_terms": sum(1 for row in accounts if int(row["days_over_terms"]) > 0),
        "outstanding_cents": sum(int(row["outstanding_cents"]) for row in accounts),
        "outstanding": format_cents(sum(int(row["outstanding_cents"]) for row in accounts)),
        "by_segment": segments,
    }


def _late_by_segment(db: Database, accounts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The same reading per trade, so a segment trading on terms it cannot meet shows."""
    from demurly.store import organisation

    segments = {
        str(row["code"]).upper(): str(row["segment"] or "")
        for row in organisation.list_customers(db.connection, active_only=False)
    }
    buckets: dict[str, dict[str, Any]] = {}
    for row in accounts:
        segment = segments.get(str(row["customer"]).upper(), "")
        bucket = buckets.setdefault(
            segment,
            {
                "segment": segment,
                "accounts": 0,
                "over_terms": 0,
                "outstanding_cents": 0,
                "worst_days": 0,
            },
        )
        bucket["accounts"] = int(bucket["accounts"]) + 1
        bucket["outstanding_cents"] = int(bucket["outstanding_cents"]) + int(
            row["outstanding_cents"]
        )
        bucket["worst_days"] = max(int(bucket["worst_days"]), int(row["days_over_terms"]))
        if int(row["days_over_terms"]) > 0:
            bucket["over_terms"] = int(bucket["over_terms"]) + 1
    rows = [
        {
            "segment": bucket["segment"],
            "accounts": bucket["accounts"],
            "over_terms": bucket["over_terms"],
            "worst_days": bucket["worst_days"],
            "outstanding": format_cents(int(bucket["outstanding_cents"])),
        }
        for bucket in buckets.values()
    ]
    rows.sort(key=lambda row: (-int(row["worst_days"]), -int(row["over_terms"])))
    return rows
