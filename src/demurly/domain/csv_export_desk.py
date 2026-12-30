"""CSV out for the desk's week: the promises, the forecast, the disputes and the held.

These files are printed for a Monday meeting rather than a month-end pack: what
was promised, what is coming, what is frozen. They sit apart from the accounting
exports so a change to a promise column cannot touch the ageing file.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from demurly.domain.csv_rows import writer as csv_writer
from demurly.domain.dates import add_days, days_between, parse_date
from demurly.domain.money import format_cents
from demurly.store.db import Database

DISPUTE_COLUMNS = (
    "id",
    "container",
    "customer",
    "charge_kind",
    "opened_on",
    "days_open",
    "age_band",
    "respond_by",
    "days_left",
    "amount",
)

CASHFLOW_COLUMNS = ("week_start", "invoices", "amount")

PROMISE_COLUMNS = (
    "id",
    "invoice",
    "customer",
    "promised_on",
    "amount",
    "days_left",
    "age_band",
    "last_chased_on",
    "kept_on",
    "broken_on",
    "broken_reason",
)

HELD_COLUMNS = (
    "id",
    "container",
    "customer",
    "charge_kind",
    "opened_on",
    "days_open",
    "amount",
)


def export_promises(
    db: Database,
    *,
    path: Path,
    open_only: bool = True,
    customer_code: str | None = None,
    due_within: int | None = None,
) -> dict[str, Any]:
    """Write the promises a customer made as a CSV a controller can work from."""
    from demurly.domain.promises import NOT_DUE, promise_age_band
    from demurly.domain.reporting import today
    from demurly.store import promise_chases as chases_store
    from demurly.store import promises as promises_store

    day = today()
    last_chase = chases_store.last_chase_by_promise(db.connection)
    rows = promises_store.list_promises(
        db.connection, open_only=open_only, customer_code=customer_code
    )
    if due_within is not None:
        horizon = add_days(day, due_within).isoformat()
        rows = [
            row
            for row in rows
            if parse_date(row["promised_on"], field="promised_on").isoformat() <= horizon
        ]
    with csv_writer(path, PROMISE_COLUMNS) as writer:
        for row in rows:
            writer.writerow(
                {
                    "id": int(row["id"]),
                    "invoice": row["invoice_number"],
                    "customer": row["customer_code"],
                    "promised_on": row["promised_on"],
                    "amount": format_cents(int(row["amount_cents"])),
                    "days_left": days_between(
                        day, parse_date(row["promised_on"], field="promised_on")
                    ),
                    "age_band": NOT_DUE
                    if days_between(day, parse_date(row["promised_on"], field="promised_on")) >= 0
                    else promise_age_band(
                        -days_between(day, parse_date(row["promised_on"], field="promised_on"))
                    ),
                    "last_chased_on": last_chase.get(int(row["id"]), ""),
                    "kept_on": row["kept_on"] or "",
                    "broken_on": row["broken_on"] or "",
                    "broken_reason": row["broken_reason"] or "",
                }
            )
    return {
        "path": str(path),
        "customer": customer_code,
        "rows": len(rows),
        "promised_cents": sum(int(row["amount_cents"]) for row in rows if row["kept_on"] is None),
    }


def export_cashflow(
    db: Database,
    *,
    path: Path,
    as_of: str,
    weeks: int = 8,
    customer_code: str | None = None,
    with_plans: bool = False,
) -> dict[str, Any]:
    """Write the week-by-week plan as a CSV a manager can take into a call."""
    from demurly.domain.cashflow import cashflow

    payload = cashflow(
        db, as_of=as_of, weeks=weeks, customer_code=customer_code, with_plans=with_plans
    )
    columns = CASHFLOW_COLUMNS + (("planned",) if with_plans else ())
    with csv_writer(path, columns) as writer:
        for row in payload["weeks_rows"]:
            writer.writerow({column: row.get(column, "") for column in columns})
    return {
        "path": str(path),
        "as_of": payload["as_of"],
        "customer": payload["customer"],
        "rows": len(payload["weeks_rows"]),
        "total": payload["total"],
        "planned": payload["planned"],
    }


def _dispute_age_band(days_open: int) -> str:
    """The band an open dispute falls in, on the bands the report prints."""
    for label, low, high in (("0-7", 0, 7), ("8-30", 8, 30), ("31-60", 31, 60), ("60+", 61, None)):
        if days_open >= low and (high is None or days_open <= high):
            return label
    return "0-7"


def export_disputes(
    db: Database, *, path: Path, as_of: str, customer_code: str | None = None
) -> dict[str, Any]:
    """Write the open disputes as a CSV a desk can work through and hand back."""
    from demurly.domain.reporting import disputes

    payload = disputes(db, as_of=as_of, customer_code=customer_code)
    rows = []
    for item in payload["open"]:
        rows.append(
            {
                "id": item["id"],
                "container": item["container"],
                "customer": item["customer"],
                "charge_kind": item["charge_kind"],
                "opened_on": item["opened_on"],
                "days_open": item["days_open"],
                "age_band": _dispute_age_band(int(item["days_open"])),
                "respond_by": item["respond_by"] or "",
                "days_left": "" if item["days_left"] is None else item["days_left"],
                "amount": "",
            }
        )
    held = held_amounts(db, as_of=as_of, customer_code=customer_code)
    for row in rows:
        row["amount"] = held.get(int(row["id"]), "")
    with csv_writer(path, DISPUTE_COLUMNS) as writer:
        for row in rows:
            writer.writerow({column: row[column] for column in DISPUTE_COLUMNS})
    return {
        "path": str(path),
        "as_of": as_of,
        "customer": payload["customer"],
        "rows": len(rows),
        "past_deadline": len(payload["past_deadline"]),
    }


def held_amounts(db: Database, *, as_of: str, customer_code: str | None = None) -> dict[int, str]:
    """The frozen amount on each open dispute, keyed by dispute id."""
    from demurly.domain.held import held

    payload = held(db, as_of=as_of, customer_code=customer_code)
    return {int(item["id"]): item["amount"] for item in payload["disputes"]}


def export_held(
    db: Database, *, path: Path, as_of: str, customer_code: str | None = None, min_days: int = 0
) -> dict[str, Any]:
    """Write the money open disputes are holding as a CSV a manager can send on."""
    from demurly.domain.held import held

    payload = held(db, as_of=as_of, customer_code=customer_code, min_days=min_days)
    with csv_writer(path, HELD_COLUMNS) as writer:
        for row in payload["disputes"]:
            writer.writerow({column: row[column] for column in HELD_COLUMNS})
    return {
        "path": str(path),
        "as_of": payload["as_of"],
        "customer": payload["customer"],
        "rows": len(payload["disputes"]),
        "held_cents": payload["held_cents"],
        "held": payload["held"],
    }
