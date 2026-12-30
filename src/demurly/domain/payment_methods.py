"""How the money actually arrives: cash, transfer, card or paper.

A collection rate says how much arrived and nothing about how. The mix matters
to the desk for reasons that are not accounting: paper and cash mean a trip to
the bank and a drawer to count, a transfer means a reference to reconcile, and a
month that swings towards paper is a month where the chasing gets slower even
though the numbers look the same. A method with a falling share is the first sign
that a customer's terms no longer match how they pay.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import format_date, parse_date
from demurly.domain.money import format_cents
from demurly.domain.months import months_back
from demurly.store.db import Database
from demurly.store.query import fetch_all


def payment_methods(
    db: Database,
    *,
    as_of: str,
    months: int = 6,
    customer_code: str | None = None,
) -> dict[str, Any]:
    """Receipts per method for each of the last months, with each method's share.

    A receipt that was reversed is not money the desk has, so it is left out of
    every figure here: a method's share of a month has to be the share of what
    stayed in the bank, not of what was typed at the counter.
    """
    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    windows = months_back(day, months)
    sql = [
        """
        SELECT p.received_on, p.method, p.amount_cents, cu.code AS customer_code
        FROM payments p
        JOIN customers cu ON cu.id = p.customer_id
        WHERE p.id NOT IN (SELECT payment_id FROM payment_reversals)
        """
    ]
    params: dict[str, Any] = {}
    if wanted is not None:
        sql.append("AND UPPER(cu.code) = :customer")
        params["customer"] = wanted
    sql.append("ORDER BY p.received_on, p.id")
    rows = fetch_all(db.connection, " ".join(sql), params)
    by_month: dict[str, dict[str, int]] = {}
    by_method: dict[str, dict[str, Any]] = {}
    by_customer: dict[str, dict[str, Any]] = {}
    receipts = 0
    for row in rows:
        received = str(row["received_on"])
        month = received[:7]
        method = str(row["method"])
        cents = int(row["amount_cents"])
        receipts += 1
        month_bucket = by_month.setdefault(month, {})
        month_bucket[method] = month_bucket.get(method, 0) + cents
        method_bucket = by_method.setdefault(
            method, {"method": method, "receipts": 0, "amount_cents": 0, "customers": set()}
        )
        method_bucket["receipts"] = int(method_bucket["receipts"]) + 1
        method_bucket["amount_cents"] = int(method_bucket["amount_cents"]) + cents
        method_bucket["customers"].add(str(row["customer_code"]))
        code = str(row["customer_code"])
        account = by_customer.setdefault(
            code, {"customer": code, "receipts": 0, "amount_cents": 0, "methods": {}}
        )
        account["receipts"] = int(account["receipts"]) + 1
        account["amount_cents"] = int(account["amount_cents"]) + cents
        methods_used = account["methods"]
        methods_used[method] = int(methods_used.get(method, 0)) + cents
    wanted_months = [month for month, _, _ in windows]
    month_rows: list[dict[str, Any]] = []
    for month, start, end in windows:
        amounts = by_month.get(month, {})
        total = sum(amounts.values())
        entry: dict[str, Any] = {
            "month": month,
            "window": [format_date(start), format_date(end)],
            "total_cents": total,
            "total": format_cents(total),
        }
        for method, cents in amounts.items():
            entry[f"{method}_cents"] = cents
            entry[method] = format_cents(cents)
            entry[f"{method}_share"] = _share(cents, total)
        month_rows.append(entry)
    total_cents = sum(int(bucket["amount_cents"]) for bucket in by_method.values())
    methods = [
        {
            "method": bucket["method"],
            "receipts": bucket["receipts"],
            "customers": len(bucket["customers"]),
            "amount_cents": int(bucket["amount_cents"]),
            "amount": format_cents(int(bucket["amount_cents"])),
            "share": _share(int(bucket["amount_cents"]), total_cents),
        }
        for bucket in by_method.values()
    ]
    methods.sort(key=lambda row: -int(row["amount_cents"]))
    accounts = [
        {
            "customer": bucket["customer"],
            "receipts": bucket["receipts"],
            "amount_cents": int(bucket["amount_cents"]),
            "amount": format_cents(int(bucket["amount_cents"])),
            "main_method": max(bucket["methods"].items(), key=lambda item: item[1])[0]
            if bucket["methods"]
            else "",
        }
        for bucket in by_customer.values()
    ]
    accounts.sort(key=lambda row: -int(row["amount_cents"]))
    segments_by_code = {
        str(row["code"]): str(row["segment"] or "unassigned")
        for row in fetch_all(db.connection, "SELECT code, segment FROM customers", {})
    }
    by_segment: dict[str, dict[str, Any]] = {}
    for account in accounts:
        segment = segments_by_code.get(str(account["customer"]), "unassigned")
        bucket = by_segment.setdefault(
            segment, {"segment": segment, "customers": 0, "receipts": 0, "cents": 0}
        )
        bucket["customers"] = int(bucket["customers"]) + 1
        bucket["receipts"] = int(bucket["receipts"]) + int(account["receipts"])
        bucket["cents"] = int(bucket["cents"]) + int(account["amount_cents"])
    segments = [
        {
            "segment": bucket["segment"],
            "customers": bucket["customers"],
            "receipts": bucket["receipts"],
            "amount_cents": int(bucket["cents"]),
            "amount": format_cents(int(bucket["cents"])),
        }
        for bucket in sorted(by_segment.values(), key=lambda item: -int(item["cents"]))
    ]
    return {
        "as_of": format_date(day),
        "customer": wanted,
        "months": month_rows,
        "month_keys": wanted_months,
        "by_method": methods,
        "by_customer": accounts,
        "by_segment": segments,
        "receipts": receipts,
        "total_cents": total_cents,
        "total": format_cents(total_cents),
    }


def _share(cents: int, total: int) -> float:
    """A method's share of the money, as a percentage, zero when nothing came in."""
    return round(100.0 * cents / total, 1) if total else 0.0


__all__ = ["payment_methods"]
