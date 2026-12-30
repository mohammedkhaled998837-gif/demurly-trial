"""What the drawer did month by month: paper in, money out, paper back.

The register answers today's question, which is what is due this week. The
treasury question is a different one: of the paper the desk took in a month, how
much turned into money, how much came back, and how long the clearing took. A
quarter where a third of the paper bounces is a credit decision, not a cashier
mistake, and it only shows up when the months are lined up next to each other.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import days_between, parse_date
from demurly.domain.money import format_cents
from demurly.store import cheques as cheques_store
from demurly.store.db import Database


def cheque_flow(
    db: Database,
    *,
    since: str | None = None,
    customer_code: str | None = None,
) -> dict[str, Any]:
    """The drawer by month of receipt, with what became of each month's paper.

    A cheque counts in the month it was received, whatever later happened to it,
    because that is the month the customer paid with paper and the month the
    decision to accept it was taken. ``cleared_days`` averages only the cheques
    that did clear, so one cheque still sitting in the drawer does not make the
    month look slow.
    """
    rows = cheques_store.list_cheques(db.connection)
    wanted = None if customer_code is None else customer_code.strip().upper()
    start = None if since is None else parse_date(since, field="since")
    months: dict[str, dict[str, Any]] = {}
    banks: dict[str, dict[str, Any]] = {}
    accounts: dict[str, dict[str, Any]] = {}
    for row in rows:
        code = str(row["customer_code"])
        if wanted is not None and code.upper() != wanted:
            continue
        received = str(row["received_on"])
        if start is not None and days_between(start, parse_date(received, field="received_on")) < 0:
            continue
        month = months.setdefault(
            received[:7],
            {
                "month": received[:7],
                "cheques": 0,
                "received_cents": 0,
                "cleared": 0,
                "cleared_cents": 0,
                "bounced": 0,
                "bounced_cents": 0,
                "held": 0,
                "held_cents": 0,
                "cancelled": 0,
                "clearing_days": 0,
                "_cleared_count": 0,
            },
        )
        amount = int(row["amount_cents"])
        month["cheques"] += 1
        month["received_cents"] += amount
        status = str(row["status"])
        account = accounts.setdefault(
            code, {"customer": code, "cheques": 0, "received_cents": 0, "bounced_cents": 0}
        )
        account["cheques"] = int(account["cheques"]) + 1
        account["received_cents"] = int(account["received_cents"]) + amount
        if status == "bounced":
            account["bounced_cents"] = int(account["bounced_cents"]) + amount
        bank = _bank(str(row["bank"] or ""))
        bank_row = banks.setdefault(
            bank,
            {
                "bank": bank,
                "cheques": 0,
                "received_cents": 0,
                "cleared_cents": 0,
                "bounced_cents": 0,
                "held_cents": 0,
            },
        )
        bank_row["cheques"] = int(bank_row["cheques"]) + 1
        bank_row["received_cents"] = int(bank_row["received_cents"]) + amount
        if status == "cleared":
            bank_row["cleared_cents"] = int(bank_row["cleared_cents"]) + amount
        elif status == "bounced":
            bank_row["bounced_cents"] = int(bank_row["bounced_cents"]) + amount
        elif status == "held":
            bank_row["held_cents"] = int(bank_row["held_cents"]) + amount
        if status == "cleared":
            month["cleared"] += 1
            month["cleared_cents"] += amount
            settled = row["settled_on"]
            if settled:
                month["clearing_days"] += days_between(
                    parse_date(received, field="received_on"),
                    parse_date(str(settled), field="settled_on"),
                )
                month["_cleared_count"] += 1
        elif status == "bounced":
            month["bounced"] += 1
            month["bounced_cents"] += amount
        elif status == "held":
            month["held"] += 1
            month["held_cents"] += amount
        else:
            month["cancelled"] += 1
    ordered = [months[key] for key in sorted(months)]
    for month in ordered:
        count = month.pop("_cleared_count")
        month["received"] = format_cents(int(month["received_cents"]))
        month["cleared_amount"] = format_cents(int(month["cleared_cents"]))
        month["bounced_amount"] = format_cents(int(month["bounced_cents"]))
        month["held_amount"] = format_cents(int(month["held_cents"]))
        month["clearing_days"] = round(month["clearing_days"] / count, 1) if count else 0.0
        month["bounce_rate"] = _rate(month["bounced_cents"], month["received_cents"])
        month["cleared_share"] = _rate(month["cleared_cents"], month["received_cents"])
    bank_rows = [
        {
            "bank": bucket["bank"],
            "cheques": bucket["cheques"],
            "received": format_cents(int(bucket["received_cents"])),
            "cleared": format_cents(int(bucket["cleared_cents"])),
            "bounced": format_cents(int(bucket["bounced_cents"])),
            "held": format_cents(int(bucket["held_cents"])),
            "bounce_rate": _rate(int(bucket["bounced_cents"]), int(bucket["received_cents"])),
        }
        for bucket in banks.values()
    ]
    bank_rows.sort(key=lambda row: (-float(row["bounce_rate"]), -int(row["cheques"])))
    customer_rows = [
        {
            "customer": bucket["customer"],
            "cheques": bucket["cheques"],
            "received": format_cents(int(bucket["received_cents"])),
            "bounced": format_cents(int(bucket["bounced_cents"])),
            "bounce_rate": _rate(int(bucket["bounced_cents"]), int(bucket["received_cents"])),
        }
        for bucket in accounts.values()
    ]
    customer_rows.sort(key=lambda row: (-int(row["cheques"]), str(row["customer"])))
    return {
        "months": ordered,
        "by_bank": bank_rows,
        "by_customer": customer_rows,
        "count": len(ordered),
        "received": _money(ordered, "received_cents"),
        "cleared": _money(ordered, "cleared_cents"),
        "bounced": _money(ordered, "bounced_cents"),
        "held": _money(ordered, "held_cents"),
        "bounce_rate": _rate(
            sum(int(row["bounced_cents"]) for row in ordered),
            sum(int(row["received_cents"]) for row in ordered),
        ),
        "cheques": sum(int(row["cheques"]) for row in ordered),
    }


def _bank(name: str) -> str:
    """The bank as it was typed, trimmed, with a blank one named for what it is.

    A cashier who does not know the bank leaves the field empty, and a row called
    nothing is worse than a row that says so.
    """
    return name.strip() or "bank not recorded"


def _money(months: list[dict[str, Any]], field: str) -> str:
    """A column total, printed the way every other report prints money."""
    return format_cents(sum(int(month[field]) for month in months))


def _rate(part: int, whole: int) -> float:
    """A share as a percentage, zero when there was nothing to divide by."""
    return round(100.0 * part / whole, 1) if whole else 0.0


__all__ = ["cheque_flow"]
