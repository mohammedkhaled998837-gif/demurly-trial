"""The receivables roll-forward: what the book opened at, moved, and closed at.

An ageing report is a photograph and a collections report is a video of one side
of the room. What an accountant has to sign is the bridge between two month ends:
the balance that opened, what was billed, what came in, what was given up, and the
balance that closed. If the bridge does not tie, one of the four numbers is wrong
and the report says which month it happened in instead of leaving it to be found
at year end.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from demurly.domain.money import format_cents
from demurly.domain.months import months_back
from demurly.store.db import Database
from demurly.store.query import fetch_all


def roll_forward(
    db: Database,
    *,
    as_of: str,
    months: int = 6,
    customer_code: str | None = None,
) -> dict[str, Any]:
    """The book month by month: opening, billed, collected, given up, closing.

    The closing balance is worked out from the movements rather than read from a
    snapshot, and the difference against what the ledger says is reported as a
    check: a roll-forward that hides its own gap is worse than none.
    """
    day = date.fromisoformat(as_of)
    wanted = None if customer_code is None else customer_code.strip().upper()
    windows = months_back(day, months)
    rows = _movements(db, wanted=wanted)
    by_month: dict[str, dict[str, int]] = {}
    for row in rows:
        month = str(row["moved_on"])[:7]
        bucket = by_month.setdefault(month, {"billed": 0, "collected": 0, "given_up": 0})
        kind = str(row["kind"])
        cents = int(row["cents"])
        if kind in bucket:
            bucket[kind] = bucket[kind] + cents
    opening = _opening(db, windows[0][1], wanted=wanted)
    months_out: list[dict[str, Any]] = []
    running = opening
    for month, _start, _end in windows:
        moved = by_month.get(month, {"billed": 0, "collected": 0, "given_up": 0})
        closing = running + int(moved["billed"]) - int(moved["collected"]) - int(moved["given_up"])
        months_out.append(
            {
                "month": month,
                "opening_cents": running,
                "opening": format_cents(running),
                "billed_cents": int(moved["billed"]),
                "billed": format_cents(int(moved["billed"])),
                "collected_cents": int(moved["collected"]),
                "collected": format_cents(int(moved["collected"])),
                "given_up_cents": int(moved["given_up"]),
                "given_up": format_cents(int(moved["given_up"])),
                "closing_cents": closing,
                "closing": format_cents(closing),
                "movement_cents": closing - running,
            }
        )
        running = closing
    actual = _outstanding_at(db, windows[-1][2], wanted=wanted)
    return {
        "as_of": as_of,
        "customer": wanted,
        "months": months_out,
        "opening_cents": opening,
        "opening": format_cents(opening),
        "closing_cents": running,
        "closing": format_cents(running),
        "actual_cents": actual,
        "actual": format_cents(actual),
        "difference_cents": running - actual,
        "difference": format_cents(running - actual),
        "ties": running == actual,
    }


def _movements(db: Database, *, wanted: str | None) -> list[dict[str, Any]]:
    """Every movement that changes what the book owes, with the day it happened."""
    rows = fetch_all(
        db.connection,
        """
        SELECT v.issued_on AS moved_on, 'billed' AS kind, v.total_cents AS cents,
               cu.code AS customer_code
        FROM invoices v
        JOIN customers cu ON cu.id = v.customer_id
        WHERE v.status <> 'void'
        UNION ALL
        SELECT p.received_on AS moved_on, 'collected' AS kind, p.amount_cents AS cents,
               cu.code AS customer_code
        FROM payments p
        JOIN customers cu ON cu.id = p.customer_id
        WHERE p.id NOT IN (SELECT payment_id FROM payment_reversals)
        UNION ALL
        SELECT c.issued_on AS moved_on, 'given_up' AS kind, c.amount_cents AS cents,
               cu.code AS customer_code
        FROM credit_notes c
        JOIN invoices v ON v.id = c.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE c.reversed_on IS NULL AND v.status <> 'void'
        UNION ALL
        SELECT w.written_on AS moved_on, 'given_up' AS kind, w.amount_cents AS cents,
               cu.code AS customer_code
        FROM write_offs w
        JOIN invoices v ON v.id = w.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE w.reversed_on IS NULL AND v.status <> 'void'
        """,
        {},
    )
    if wanted is None:
        return rows
    return [row for row in rows if str(row["customer_code"]).upper() == wanted]


def _opening(db: Database, before: date, *, wanted: str | None) -> int:
    """What the book owed the day before the first month being reported."""
    total = 0
    for row in _movements(db, wanted=wanted):
        if str(row["moved_on"]) >= before.isoformat():
            continue
        total += int(row["cents"]) if row["kind"] == "billed" else -int(row["cents"])
    return total


def _outstanding_at(db: Database, at: date, *, wanted: str | None) -> int:
    """What the ledger says is owed at a date, worked out from the same movements."""
    total = 0
    for row in _movements(db, wanted=wanted):
        if str(row["moved_on"]) > at.isoformat():
            continue
        total += int(row["cents"]) if row["kind"] == "billed" else -int(row["cents"])
    return total


__all__ = ["roll_forward"]
