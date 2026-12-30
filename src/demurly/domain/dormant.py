"""Accounts that stopped sending work, and whether they still owe for the last lot.

A customer with no invoice for six months is two different stories. If the balance
is clear, the desk has lost the account and nobody noticed, which is a sales
problem worth a call. If the balance is not clear, the desk has lost the account
and is still carrying its debt, which is a credit problem and a worse one, because
the customer has no reason left to answer the phone.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.fragments import OWED_BY_THIS_CUSTOMER, compose
from demurly.store.query import fetch_all


def dormant_accounts(
    db: Database,
    *,
    as_of: str,
    quiet_days: int = 120,
    customer_code: str | None = None,
) -> dict[str, Any]:
    """Accounts with no invoice for a while, split by whether they still owe.

    The quiet is measured from the last invoice issued, not from the last booking:
    a booking that was never billed is a billing failure, and it belongs on the
    unbilled report rather than being read as a customer who left.
    """
    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    rows = fetch_all(
        db.connection,
        compose(
            """
        SELECT cu.code AS customer_code, cu.name AS name, cu.active AS active,
               (SELECT MAX(v.issued_on) FROM invoices v
                 WHERE v.customer_id = cu.id AND v.status <> 'void') AS last_billed_on,
               """,
            OWED_BY_THIS_CUSTOMER,
            """
               AS owed_cents, cu.segment AS segment
        FROM customers cu
        """,
        ),
        {},
    )
    accounts: list[dict[str, Any]] = []
    for row in rows:
        code = str(row["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        last = row["last_billed_on"]
        quiet = (
            days_between(parse_date(str(last), field="last_billed_on"), day)
            if last is not None
            else None
        )
        if quiet is not None and quiet < quiet_days:
            continue
        owed = int(row["owed_cents"] or 0)
        accounts.append(
            {
                "customer": code,
                "name": row["name"],
                "segment": str(row["segment"] or ""),
                "active": bool(row["active"]),
                "last_billed_on": last,
                "quiet_days": quiet,
                "never_billed": last is None,
                "owed_cents": owed,
                "owed": format_cents(owed),
                "story": "lost the account and is still carrying its debt"
                if owed
                else "lost the account",
            }
        )
    accounts.sort(key=lambda row: (-int(row["owed_cents"]), -(int(row["quiet_days"] or 0))))
    by_month: dict[str, dict[str, Any]] = {}
    for row in accounts:
        month = str(row["last_billed_on"])[:7] if row["last_billed_on"] else "never billed"
        bucket = by_month.setdefault(month, {"month": month, "accounts": 0, "owed_cents": 0})
        bucket["accounts"] = int(bucket["accounts"]) + 1
        bucket["owed_cents"] = int(bucket["owed_cents"]) + int(row["owed_cents"])
    months = [
        {
            "month": bucket["month"],
            "accounts": bucket["accounts"],
            "owed": format_cents(int(bucket["owed_cents"])),
            "owed_cents": int(bucket["owed_cents"]),
        }
        for bucket in sorted(by_month.values(), key=lambda item: str(item["month"]))
    ]
    by_segment: dict[str, dict[str, Any]] = {}
    for row in accounts:
        bucket = by_segment.setdefault(
            str(row["segment"]),
            {"segment": str(row["segment"]), "accounts": 0, "owed_cents": 0},
        )
        bucket["accounts"] = int(bucket["accounts"]) + 1
        bucket["owed_cents"] = int(bucket["owed_cents"]) + int(row["owed_cents"])
    segments = [
        {
            "segment": bucket["segment"],
            "accounts": bucket["accounts"],
            "owed": format_cents(int(bucket["owed_cents"])),
            "owed_cents": int(bucket["owed_cents"]),
        }
        for bucket in by_segment.values()
    ]
    segments.sort(key=lambda row: (-int(row["owed_cents"]), str(row["segment"])))
    return {
        "as_of": format_date(day),
        "quiet_days": quiet_days,
        "customer": wanted,
        "accounts": accounts,
        "count": len(accounts),
        "owing": sum(1 for row in accounts if int(row["owed_cents"]) > 0),
        "owed_cents": sum(int(row["owed_cents"]) for row in accounts),
        "owed": format_cents(sum(int(row["owed_cents"]) for row in accounts)),
        "by_segment": segments,
        "by_month": months,
    }


__all__ = ["dormant_accounts"]
