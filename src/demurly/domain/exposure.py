"""What the desk is owed and what is still earning: overdue money and utilisation."""

from __future__ import annotations

from typing import Any

from demurly.domain.balances import outstanding_cents
from demurly.domain.dates import format_date, parse_date
from demurly.domain.money import format_cents
from demurly.store import operations_reports, reports
from demurly.store.db import Database


def overdue(
    db: Database,
    *,
    as_of: str,
    customer_code: str | None = None,
    min_days: int = 0,
    min_amount_cents: int = 0,
) -> dict[str, Any]:
    """Invoices past their due date with money still outstanding.

    With ``customer_code`` the report answers for one account, which is the list a
    controller reads before a call rather than the whole book. ``min_days`` keeps
    only the invoices that are at least that many days late, which is the list a
    desk escalates rather than the whole dunning run.
    """
    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    rows = reports.overdue_invoices(db.connection, as_of=day.isoformat())
    invoices = []
    total = 0
    for row in rows:
        outstanding = outstanding_cents(row)
        if outstanding <= 0:
            continue
        if wanted is not None and str(row["customer_code"]).upper() != wanted:
            continue
        if int(row["days_late"]) < min_days:
            continue
        if outstanding < min_amount_cents:
            continue
        total += outstanding
        invoices.append(
            {
                "number": row["number"],
                "customer_code": row["customer_code"],
                "due_on": row["due_on"],
                "total": format_cents(int(row["total_cents"])),
                "paid": format_cents(int(row["paid_cents"])),
                "credited": format_cents(int(row["credited_cents"])),
                "written_off": format_cents(int(row["written_off_cents"])),
                "outstanding": format_cents(outstanding),
                "days_late": int(row["days_late"]),
            }
        )
    from demurly.domain.credits import unused_money
    from demurly.domain.segments import roll_up, segment_map

    return {
        "as_of": format_date(day),
        "customer": wanted,
        "on_account": unused_money(
            db.connection, as_of=day.isoformat(), owing={row["customer_code"] for row in invoices}
        ),
        "min_days": min_days,
        "min_amount": format_cents(min_amount_cents),
        "invoices": invoices,
        "outstanding_cents": total,
        "by_segment": roll_up(
            [
                {"customer": row["customer_code"], "outstanding_cents": _cents(row["outstanding"])}
                for row in invoices
            ],
            segments=segment_map(db),
            cents_keys=("outstanding_cents",),
        ),
    }


def _cents(amount: str) -> int:
    """A formatted money column back to cents, for the rollup."""
    from demurly.domain.money import parse_cents

    return parse_cents(amount, field="amount")


def utilisation(db: Database) -> dict[str, Any]:
    """Equipment days and TEU-days per carrier, with the free-time share."""
    rows = []
    for row in operations_reports.utilisation_by_carrier(db.connection):
        elapsed = int(row["elapsed_days"] or 0)
        billable = int(row["billable_days"] or 0)
        share = 0.0 if elapsed == 0 else round((elapsed - billable) / elapsed * 100, 1)
        rows.append(
            {
                "carrier": row["carrier_code"],
                "containers": int(row["containers"]),
                "teu": int(row["teu"] or 0),
                "periods": int(row["periods"]),
                "elapsed_days": elapsed,
                "billable_days": billable,
                "free_time_share_pct": share,
                "teu_days": int(row["teu_days"] or 0),
            }
        )
    return {"carriers": rows}
