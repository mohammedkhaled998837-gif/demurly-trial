"""Rolling a per-customer report up by the segment the desk groups customers by.

Four reports learned to roll up by segment one at a time, and each of them wrote
the same lookup and the same bucket loop. A rollup that is spelled differently in
each report is a rollup that disagrees with itself, so the wording lives here and
the reports pass in the money columns they carry.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from demurly.store import organisation
from demurly.store.db import Database

UNASSIGNED = "unassigned"


def segment_map(db: Database) -> dict[str, str]:
    """Every customer code mapped to its segment, or to ``unassigned``."""
    return {
        str(customer["code"]): str(customer["segment"] or "") or UNASSIGNED
        for customer in organisation.list_customers(db.connection, active_only=False)
    }


def roll_up(
    rows: Sequence[Mapping[str, Any]],
    *,
    segments: dict[str, str],
    key: str = "customer",
    count_key: str | None = None,
    cents_keys: tuple[str, ...] = (),
    label: str = "segment",
) -> list[dict[str, Any]]:
    """Sum the money columns of a per-customer report into one row per segment.

    ``cents_keys`` names the columns holding cents, which are summed and also
    formatted into the matching column without the suffix. ``count_key`` is summed
    as a plain number when a report carries one, so the rollup can say how many
    accounts or promises are behind the money.
    """
    from demurly.domain.money import format_cents

    totals: dict[str, dict[str, Any]] = {}
    for row in rows:
        bucket = totals.setdefault(
            segments.get(str(row.get(key, "")), UNASSIGNED),
            {label: None, **dict.fromkeys(cents_keys, 0)},
        )
        bucket[label] = segments.get(str(row.get(key, "")), UNASSIGNED)
        for name in cents_keys:
            bucket[name] = int(bucket[name]) + int(row.get(name, 0))
        if count_key is not None:
            bucket[count_key] = int(bucket.get(count_key, 0)) + int(row.get(count_key, 1))
    out: list[dict[str, Any]] = []
    for label_name in sorted(totals):
        bucket = totals[label_name]
        entry: dict[str, Any] = {label: label_name}
        for name in cents_keys:
            entry[name] = int(bucket[name])
            entry[name.removesuffix("_cents")] = format_cents(int(bucket[name]))
        if count_key is not None:
            entry[count_key] = int(bucket.get(count_key, 0))
        out.append(entry)
    sort_key = cents_keys[0] if cents_keys else None
    if sort_key is not None:
        out.sort(key=lambda row: -int(row[sort_key]))
    return out


__all__ = ["UNASSIGNED", "roll_up", "segment_map"]
