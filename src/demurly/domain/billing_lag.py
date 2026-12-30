"""How long the desk takes to bill the work it has already done.

A container that came back on the third and was billed on the twenty-eighth is
twenty-five days the desk worked for nothing: the money is earned, nobody owes it
yet, and the customer's claim window is running down while the invoice does not
exist. Unbilled money is reported as a total; the lag says who is slow and by how
much, which is the only form of it a supervisor can act on.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, parse_date
from demurly.domain.money import format_cents
from demurly.domain.report_types import (
    BillingLagCustomer,
    BillingLagMonth,
    BillingLagPeriod,
    BillingLagReport,
)
from demurly.store.db import Database
from demurly.store.query import fetch_all


def billing_lag(
    db: Database,
    *,
    customer_code: str | None = None,
    min_days: int = 0,
) -> BillingLagReport:
    """The days between a charge period ending and the invoice that bills it.

    The lag is measured from the day the period closed to the day the invoice was
    issued, because that is the window in which the desk held a finished piece of
    work and no bill. A period that is not on any invoice yet is reported as
    waiting rather than left out: it is the worst case of the same problem.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT cu.code AS customer_code, c.number AS container_number, p.charge_kind,
               p.end_on, p.amount_cents, p.status AS period_status,
               v.number AS invoice_number, v.issued_on
        FROM charge_periods p
        JOIN containers c ON c.id = p.container_id
        JOIN bookings b ON b.id = p.booking_id
        JOIN customers cu ON cu.id = b.customer_id
        LEFT JOIN invoice_lines l ON l.period_id = p.id
        LEFT JOIN invoices v ON v.id = l.invoice_id AND v.status <> 'void'
        WHERE p.status <> 'void'
          AND (:wanted IS NULL OR upper(cu.code) = :wanted)
          AND (
              :min_days <= 0
              OR (
                  v.issued_on IS NOT NULL
                  AND CAST(julianday(v.issued_on) - julianday(p.end_on) AS INTEGER) >= :min_days
              )
              OR v.issued_on IS NULL
          )
        """,
        {
            "wanted": None if customer_code is None else customer_code.strip().upper(),
            "min_days": min_days,
        },
    )
    wanted = None if customer_code is None else customer_code.strip().upper()
    periods: list[BillingLagPeriod] = []
    for row in rows:
        code = str(row["customer_code"])
        issued = row["issued_on"]
        if issued is None:
            periods.append(
                {
                    "customer": code,
                    "container": row["container_number"],
                    "kind": row["charge_kind"],
                    "end_on": row["end_on"],
                    "invoice": None,
                    "issued_on": None,
                    "days": None,
                    "amount": format_cents(int(row["amount_cents"])),
                    "amount_cents": int(row["amount_cents"]),
                    "waiting": True,
                }
            )
            continue
        days = days_between(
            parse_date(str(row["end_on"]), field="end_on"),
            parse_date(str(issued), field="issued_on"),
        )
        if days < min_days:
            continue
        periods.append(
            {
                "customer": code,
                "container": row["container_number"],
                "kind": row["charge_kind"],
                "end_on": row["end_on"],
                "invoice": row["invoice_number"],
                "issued_on": issued,
                "days": days,
                "amount": format_cents(int(row["amount_cents"])),
                "amount_cents": int(row["amount_cents"]),
                "waiting": False,
            }
        )
    by_customer: dict[str, dict[str, Any]] = {}
    for period in periods:
        bucket = by_customer.setdefault(
            str(period["customer"]),
            {
                "customer": str(period["customer"]),
                "periods": 0,
                "waiting": 0,
                "days": 0,
                "billed_days": 0,
                "amount_cents": 0,
            },
        )
        bucket["periods"] = int(bucket["periods"]) + 1
        bucket["amount_cents"] = int(bucket["amount_cents"]) + int(period["amount_cents"])
        if period["waiting"]:
            bucket["waiting"] = int(bucket["waiting"]) + 1
            continue
        bucket["days"] = int(bucket["days"]) + int(period["days"] or 0)
        bucket["billed_days"] = int(bucket["billed_days"]) + 1
    customers: list[BillingLagCustomer] = [
        {
            "customer": bucket["customer"],
            "periods": bucket["periods"],
            "waiting": bucket["waiting"],
            "average_days": round(int(bucket["days"]) / int(bucket["billed_days"]), 1)
            if int(bucket["billed_days"])
            else 0.0,
            "amount": format_cents(int(bucket["amount_cents"])),
            "amount_cents": int(bucket["amount_cents"]),
        }
        for bucket in by_customer.values()
    ]
    customers.sort(key=lambda row: (-float(row["average_days"]), -int(row["amount_cents"])))
    by_month: dict[str, dict[str, Any]] = {}
    for period in periods:
        month = str(period["end_on"])[:7]
        bucket = by_month.setdefault(
            month,
            {"month": month, "periods": 0, "waiting": 0, "days": 0, "billed": 0, "cents": 0},
        )
        bucket["periods"] = int(bucket["periods"]) + 1
        bucket["cents"] = int(bucket["cents"]) + int(period["amount_cents"])
        if period["waiting"]:
            bucket["waiting"] = int(bucket["waiting"]) + 1
            continue
        bucket["days"] = int(bucket["days"]) + int(period["days"] or 0)
        bucket["billed"] = int(bucket["billed"]) + 1
    months: list[BillingLagMonth] = [
        {
            "month": bucket["month"],
            "periods": bucket["periods"],
            "waiting": bucket["waiting"],
            "average_days": round(int(bucket["days"]) / int(bucket["billed"]), 1)
            if int(bucket["billed"])
            else 0.0,
            "amount": format_cents(int(bucket["cents"])),
            "amount_cents": int(bucket["cents"]),
        }
        for bucket in sorted(by_month.values(), key=lambda item: str(item["month"]))
    ]
    billed = [row for row in periods if not row["waiting"]]
    total_days = sum(int(row["days"] or 0) for row in billed)
    return {
        "customer": wanted,
        "min_days": min_days,
        "periods": periods,
        "count": len(periods),
        "waiting": sum(1 for row in periods if row["waiting"]),
        "average_days": round(total_days / len(billed), 1) if billed else 0.0,
        "by_customer": customers,
        "by_month": months,
    }


__all__ = ["billing_lag"]
