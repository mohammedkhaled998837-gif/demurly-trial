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
    """Receipts, presentations and outcomes belong to their own calendar months."""
    from demurly.store.money_days import movements

    register = {r["id"]: r for r in cheques_store.list_cheques(db.connection)}
    events = movements(db.connection, customer=customer_code)
    if since:
        parse_date(since, field="since")
    months: dict[str, dict[str, Any]] = {}
    banks: dict[str, dict[str, Any]] = {}
    accounts: dict[str, dict[str, Any]] = {}
    held = held_amount = 0
    for item in events:
        if not item["event"].startswith("cheque"):
            continue
        row = register[item["source_id"]]
        code = row["customer_code"]
        received = row["received_on"]
        amount = abs(item["cents"])
        entering = item["event"] in {"cheque", "cheque_redeposited", "cheque_returned"}
        opening = since is not None and item["day"] < since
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
        bank_row["held_cents"] += amount if entering else -amount
        if opening:
            held += 1 if entering else -1
            held_amount += amount if entering else -amount
            continue
        period = item["day"][:7]
        month = months.setdefault(
            period,
            {
                "month": period,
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
        status = item["event"].removeprefix("cheque_")
        if status in {"cheque", "redeposited", "returned"}:
            status = "held"
        else:
            month["held"] -= 1
            month["held_cents"] -= amount
        incoming = int(item["event"] == "cheque")
        month["cheques"] += incoming
        month["received_cents"] += amount * incoming
        account = accounts.setdefault(
            code, {"customer": code, "cheques": 0, "received_cents": 0, "bounced_cents": 0}
        )
        account["cheques"] = int(account["cheques"]) + incoming
        account["received_cents"] = int(account["received_cents"]) + amount * incoming
        if status == "bounced":
            account["bounced_cents"] = int(account["bounced_cents"]) + amount
        bank_row["cheques"] = int(bank_row["cheques"]) + incoming
        bank_row["received_cents"] = int(bank_row["received_cents"]) + amount * incoming
        if status == "cleared":
            bank_row["cleared_cents"] = int(bank_row["cleared_cents"]) + amount
        elif status == "bounced":
            bank_row["bounced_cents"] = int(bank_row["bounced_cents"]) + amount
        if status == "cleared":
            month["cleared"] += 1
            month["cleared_cents"] += amount
            settled = item["day"]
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
        held += month["held"]
        held_amount += month["held_cents"]
        month["held"] = held
        month["held_cents"] = held_amount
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
        if any(v for k, v in bucket.items() if k != "bank")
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
        "held": format_cents(held_amount),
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
