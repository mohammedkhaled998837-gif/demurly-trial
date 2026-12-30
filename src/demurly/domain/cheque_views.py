"""The drawer read four ways: per account, per bank, by maturity and by month."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents


def held_by_customer(held: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Held cheques per account, biggest first.

    A controller reading the drawer for a credit decision wants the account, not
    the paper: how much of this customer's debt is already sitting in the drawer.
    """
    totals: dict[str, dict[str, Any]] = {}
    for entry in held:
        code = str(entry["customer"])
        bucket = totals.setdefault(
            code, {"customer": code, "cheques": 0, "amount_cents": 0, "earliest_due": None}
        )
        bucket["cheques"] = int(bucket["cheques"]) + 1
        bucket["amount_cents"] = int(bucket["amount_cents"]) + int(entry["amount_cents"])
        if bucket["earliest_due"] is None or str(entry["due_on"]) < str(bucket["earliest_due"]):
            bucket["earliest_due"] = entry["due_on"]
    rows = [
        {
            "customer": bucket["customer"],
            "cheques": bucket["cheques"],
            "amount": format_cents(int(bucket["amount_cents"])),
            "amount_cents": int(bucket["amount_cents"]),
            "earliest_due": bucket["earliest_due"],
        }
        for bucket in totals.values()
    ]
    rows.sort(key=lambda row: (-int(row["amount_cents"]), str(row["customer"])))
    return rows


def maturity_bands(held: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Held cheques by how soon they can be presented.

    A bank run is planned by the week, so the drawer is counted in bands rather
    than listed one by one: what is late, what falls due this week, and what is
    still a month away.
    """
    bands = ("overdue", "0-7", "8-30", "31-60", "60+")
    totals = {band: {"cheques": 0, "amount_cents": 0} for band in bands}
    for entry in held:
        left = entry["days_left"]
        if left is None:
            band = "60+"
        elif left < 0:
            band = "overdue"
        elif left <= 7:
            band = "0-7"
        elif left <= 30:
            band = "8-30"
        elif left <= 60:
            band = "31-60"
        else:
            band = "60+"
        totals[band]["cheques"] = int(totals[band]["cheques"]) + 1
        totals[band]["amount_cents"] = int(totals[band]["amount_cents"]) + int(
            entry["amount_cents"]
        )
    return [
        {
            "band": band,
            "cheques": totals[band]["cheques"],
            "amount": format_cents(int(totals[band]["amount_cents"])),
            "amount_cents": int(totals[band]["amount_cents"]),
        }
        for band in bands
    ]


def held_by_bank(held: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Held cheques per bank, soonest first: which bank's paper is in the drawer.

    A desk presents cheques in one trip, so the list it takes to the bank is a
    list per bank rather than one per customer.
    """
    totals: dict[str, dict[str, Any]] = {}
    for entry in held:
        bank = str(entry["bank"] or "unspecified")
        bucket = totals.setdefault(
            bank, {"bank": bank, "cheques": 0, "amount_cents": 0, "earliest_due": None}
        )
        bucket["cheques"] = int(bucket["cheques"]) + 1
        bucket["amount_cents"] = int(bucket["amount_cents"]) + int(entry["amount_cents"])
        earliest = bucket["earliest_due"]
        if earliest is None or str(entry["due_on"]) < str(earliest):
            bucket["earliest_due"] = entry["due_on"]
    rows = []
    for bucket in totals.values():
        rows.append(
            {
                "bank": bucket["bank"],
                "cheques": bucket["cheques"],
                "amount": format_cents(int(bucket["amount_cents"])),
                "amount_cents": int(bucket["amount_cents"]),
                "earliest_due": bucket["earliest_due"],
            }
        )
    rows.sort(key=lambda row: (-int(row["amount_cents"]), str(row["earliest_due"])))
    return rows


def due_by_month(held: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Held cheques by the month they fall due: how much paper lands each month.

    A bank run is planned by the week, but a cash forecast is read by the month,
    and a drawer that is all due in one month is a month with no paper in it.
    """
    totals: dict[str, dict[str, Any]] = {}
    for entry in held:
        month = str(entry["due_on"])[:7]
        bucket = totals.setdefault(month, {"month": month, "cheques": 0, "amount_cents": 0})
        bucket["cheques"] = int(bucket["cheques"]) + 1
        bucket["amount_cents"] = int(bucket["amount_cents"]) + int(entry["amount_cents"])
    return [
        {
            "month": bucket["month"],
            "cheques": bucket["cheques"],
            "amount": format_cents(int(bucket["amount_cents"])),
            "amount_cents": int(bucket["amount_cents"]),
        }
        for bucket in sorted(totals.values(), key=lambda item: str(item["month"]))
    ]


__all__ = ["due_by_month", "held_by_bank", "held_by_customer", "maturity_bands"]
