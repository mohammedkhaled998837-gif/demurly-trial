"""The small credit helpers: age bands, held money grouped, and limit headroom."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents, parse_cents

# The buckets the receivable ageing uses too: low day, high day, label.
AGE_BUCKETS = ((0, 30, "0-30"), (31, 60, "31-60"), (61, 90, "61-90"), (91, None, "90+"))


def credits_by_customer(credits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The same money grouped by customer, with the oldest receipt they hold.

    A customer holding several deposits is a conversation waiting to happen, so
    the report answers who holds what and how long the oldest one has waited.
    """
    grouped: dict[str, dict[str, Any]] = {}
    for credit in credits:
        code = str(credit["customer"])
        entry = grouped.setdefault(
            code, {"customer": code, "credits": 0, "amount_cents": 0, "oldest_days": 0}
        )
        entry["credits"] = int(entry["credits"]) + 1
        entry["amount_cents"] = int(entry["amount_cents"]) + int(credit["remaining_cents"])
        entry["oldest_days"] = max(int(entry["oldest_days"]), int(credit["days_held"]))
    rows = []
    for entry in grouped.values():
        rows.append(
            {
                "customer": entry["customer"],
                "credits": entry["credits"],
                "amount_cents": entry["amount_cents"],
                "amount": format_cents(int(entry["amount_cents"])),
                "oldest_days": entry["oldest_days"],
            }
        )
    return sorted(rows, key=lambda row: (-int(row["amount_cents"]), str(row["customer"])))


def credits_ageing(credits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Unapplied money bucketed by how long it has waited: 0-30, 31-60, 61-90, over 90.

    The same buckets the receivable ageing uses, because the desk reads the two
    side by side: money owed for ninety days and money held for ninety days are
    two halves of the same conversation.
    """
    edges = AGE_BUCKETS
    buckets: list[dict[str, Any]] = [
        {"bucket": label, "credits": 0, "amount_cents": 0, "amount": format_cents(0)}
        for _, _, label in edges
    ]
    for credit in credits:
        days = int(credit["days_held"])
        for index, (low, high, _) in enumerate(edges):
            if days >= low and (high is None or days <= high):
                running = int(buckets[index]["amount_cents"]) + int(credit["remaining_cents"])
                buckets[index]["credits"] = int(buckets[index]["credits"]) + 1
                buckets[index]["amount_cents"] = running
                buckets[index]["amount"] = format_cents(running)
                break
    return buckets


def today_iso() -> str:
    """Today, for the reports that need a date and were given none."""
    from demurly.domain.reporting import today

    return today().isoformat()


def headroom_cents(row: dict[str, Any]) -> int:
    """The room left under the limit, from the formatted exposure row."""
    return parse_cents(str(row["headroom"]), field="headroom")


__all__ = ["AGE_BUCKETS", "credits_ageing", "credits_by_customer", "headroom_cents", "today_iso"]
