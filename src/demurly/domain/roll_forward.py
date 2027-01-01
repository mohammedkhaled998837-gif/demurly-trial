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
from demurly.store.money_days import APPLIED, LOSSES, SALES, movements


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
    rows = movements(db.connection, end=as_of, customer=wanted)
    opening = 0
    by_month: dict[str, dict[str, int]] = {}
    for row in rows:
        event = row["event"]
        if event not in SALES | APPLIED | LOSSES:
            continue
        if row["day"] < windows[0][1].isoformat():
            opening += row["cents"]
            continue
        month = row["day"][:7]
        bucket = by_month.setdefault(month, {"billed": 0, "collected": 0, "given_up": 0})
        if event in {"invoice", "void"}:
            bucket["billed"] += row["cents"]
        elif event in APPLIED:
            bucket["collected"] -= row["cents"]
        else:
            bucket["given_up"] -= row["cents"]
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
    from demurly.domain.balances import outstanding_cents
    from demurly.store.reports import open_invoices_with_paid

    actual = sum(
        outstanding_cents(i)
        for i in open_invoices_with_paid(db.connection, as_of=as_of)
        if wanted is None or i["customer_code"] == wanted
    )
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
