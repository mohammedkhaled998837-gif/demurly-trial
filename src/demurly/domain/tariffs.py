"""Per-diem tariffs: contiguous day tiers priced progressively.

A tier table answers one question: what does day N cost? The tiers must start at
day one and leave no gap, because a gap is a day the customer gets for free by
accident. Pricing is progressive - day 6 at the second tier's rate does not
reprice days 1 to 5 - which is how carriers publish demurrage and detention.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from demurly.specs.errors import DemurlyError, ErrorCode


@dataclass(frozen=True)
class Tier:
    """One band of days with a single daily rate."""

    from_day: int
    to_day: int | None
    per_day_cents: int

    def covers(self, day: int) -> bool:
        """True when this tier prices the given day number, counting from one."""
        if day < self.from_day:
            return False
        return self.to_day is None or day <= self.to_day

    def as_dict(self) -> dict[str, Any]:
        """JSON-ready form."""
        return {
            "from_day": self.from_day,
            "to_day": self.to_day,
            "per_day_cents": self.per_day_cents,
        }


def parse_tiers(rows: list[dict[str, Any]]) -> tuple[Tier, ...]:
    """Validate a tier table: starts at day one, contiguous, non-negative rates."""
    if not rows:
        raise DemurlyError(
            ErrorCode.MISSING_FIELD, "a tariff needs at least one tier", field="tiers"
        )
    tiers: list[Tier] = []
    expected_from = 1
    for index, row in enumerate(rows):
        try:
            from_day = int(row["from_day"])
            to_raw = row.get("to_day")
            per_day = int(row["per_day_cents"])
        except (KeyError, TypeError, ValueError) as exc:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"tier {index + 1} needs integer from_day, to_day and per_day_cents",
                field="tiers",
            ) from exc
        to_day = None if to_raw is None else int(to_raw)
        if from_day != expected_from:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"tier {index + 1} starts at day {from_day}, expected {expected_from}",
                field="tiers",
            )
        if to_day is not None and to_day < from_day:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"tier {index + 1} ends before it starts: {from_day}..{to_day}",
                field="tiers",
            )
        if per_day < 0:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"tier {index + 1} has a negative rate",
                field="tiers",
            )
        if to_day is None and index != len(rows) - 1:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                "only the last tier may stay open-ended",
                field="tiers",
            )
        tiers.append(Tier(from_day=from_day, to_day=to_day, per_day_cents=per_day))
        if to_day is not None:
            expected_from = to_day + 1
    return tuple(tiers)


def serialise_tiers(tiers: tuple[Tier, ...]) -> str:
    """Store a validated tier table as JSON."""
    return json.dumps([tier.as_dict() for tier in tiers])


def load_tiers(raw: str) -> tuple[Tier, ...]:
    """Read a stored tier table back into objects, re-validating it."""
    return parse_tiers(json.loads(raw))


def price_days(tiers: tuple[Tier, ...], days: int) -> int:
    """Price ``days`` billable days against a tier table, in cents."""
    if days < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, f"days must not be negative; got {days}", field="days"
        )
    total = 0
    remaining = days
    for tier in tiers:
        if remaining <= 0:
            break
        span = remaining if tier.to_day is None else min(remaining, tier.to_day - tier.from_day + 1)
        total += span * tier.per_day_cents
        remaining -= span
    if remaining > 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            "the tier table ends before it prices every billable day",
            field="tiers",
        )
    return total


def average_daily_cents(tiers: tuple[Tier, ...], days: int) -> int:
    """Rounded average daily rate, used for invoice line unit prices."""
    if days <= 0:
        return 0
    total = price_days(tiers, days)
    return int((total + days // 2) // days)


def describe(tiers: tuple[Tier, ...]) -> str:
    """Human-readable summary such as ``1-5: 15.00, 6+: 30.00``."""
    parts: list[str] = []
    for tier in tiers:
        span = f"{tier.from_day}+" if tier.to_day is None else f"{tier.from_day}-{tier.to_day}"
        whole, part = divmod(tier.per_day_cents, 100)
        parts.append(f"{span}: {whole}.{part:02d}")
    return ", ".join(parts)


def validate_free_days(free_days: int) -> int:
    """Free days must be a sane count of days, or the table prices nothing."""
    if not 0 <= free_days <= 365:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"free_days must be between 0 and 365; got {free_days}",
            field="free_days",
        )
    return free_days
