"""Dated ledger facts. Cash, applications and non-cash register events stay distinct."""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.domain.dates import parse_date
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.query import fetch_all

SALES = {"invoice", "void", "credit_note", "credit_reversal"}
CASH = {"receipt", "return"}
APPLIED = {"allocation", "release"}
LOSSES = {"write_off", "write_off_reversal"}


def check_window(start: str | None, end: str | None) -> None:
    if start and end and parse_date(start, field="from") > parse_date(end, field="to"):
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"--from {start} is after --to {end}. Put the earlier date first.",
            field="to",
        )


def on_account(entries: list[dict[str, Any]]) -> dict[str, int]:
    """Cents each customer had with the desk that no bill had taken, from the movements."""
    held: dict[str, int] = {}
    for entry in entries:
        if entry["event"] in CASH | APPLIED:
            code = str(entry["customer"])
            held[code] = held.get(code, 0) + int(entry["cents"])
    return held


def movements(
    conn: sqlite3.Connection,
    *,
    start: str | None = None,
    end: str | None = None,
    customer: str | None = None,
) -> list[dict[str, Any]]:
    """Signed amounts on inclusive civil dates, ordered independently of current status."""
    check_window(start, end)
    rows = fetch_all(
        conn,
        """
        SELECT e.*,c.code AS customer,v.number,v.vat_number,p.method,p.reference
        FROM money_events e JOIN customers c ON e.customer_id=c.id
        LEFT JOIN invoices v ON e.invoice_id=v.id LEFT JOIN payments p ON p.id=e.payment_id
        WHERE e.day IS NOT NULL AND (:start IS NULL OR e.day>=:start)
        AND (:end IS NULL OR e.day<=:end) AND (:code IS NULL OR c.code=:code)
        ORDER BY e.day,e.source_id,e.event""",
        {"start": start, "end": end, "code": customer.strip().upper() if customer else None},
    )

    # A later partial release splits a stored allocation. Preserve the initial
    # posting as a single entry on earlier statements.
    grouped: dict[tuple[Any, ...], dict[str, Any]] = {}
    result = []
    for row in rows:
        key = (row["day"], row["event"], row["source_id"], row["invoice_id"])
        if key in grouped and row["event"] in APPLIED:
            grouped[key]["cents"] += row["cents"]
        else:
            grouped[key] = row
            result.append(row)
    return result
