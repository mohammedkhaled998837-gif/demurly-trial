"""The segment rollups for the credit reports.

Every credit report can be read per account or per trade, and the four rollups
that made that possible lived inside `credit_reporting.py` until the file grew
past what one page should hold. They stay together because they share one
question: which trade does this money belong to.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database


def exposure_by_segment(db: Database, rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Exposure rolled up by segment, with the headroom left in each.

    Headroom is the figure a segment is argued about in: a trade can be inside its
    limits account by account and still have no room left for the next booking.
    """
    from demurly.domain.segments import roll_up, segment_map

    rolled = roll_up(
        rows,
        segments=segment_map(db),
        cents_keys=("outstanding_cents", "credit_cents", "credit_limit_cents", "promised_cents"),
    )
    for row in rolled:
        limit = int(row["credit_limit_cents"])
        exposed = int(row["outstanding_cents"]) - int(row["credit_cents"])
        row["headroom"] = "unlimited" if limit == 0 else format_cents(max(0, limit - exposed))
        row["over_limit_accounts"] = sum(
            1
            for item in rows
            if bool(item.get("over_limit")) and segment_of(db, item) == row["segment"]
        )
    rolled.sort(key=lambda row: -int(row["outstanding_cents"]))
    return rolled


def segment_of(db: Database, row: Mapping[str, Any]) -> str:
    """The segment of one exposure row, through the same map the rollup used."""
    from demurly.domain.segments import segment_map

    return segment_map(db).get(str(row["customer"]), "unassigned")


def review_by_segment(db: Database, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The verdicts counted per segment, which is the shape a manager acts on.

    A book with two holds is a fact; two holds inside one trade is a decision about
    that trade, and a segment where a third of the accounts are on watch is a
    conversation about terms rather than about two phone calls.
    """
    from demurly.domain.segments import segment_map

    segments = segment_map(db)
    buckets: dict[str, dict[str, int]] = {}
    for row in rows:
        label = segments.get(str(row["customer"]), "unassigned")
        bucket = buckets.setdefault(label, {"hold": 0, "watch": 0, "ok": 0, "accounts": 0})
        bucket[str(row["verdict"])] += 1
        bucket["accounts"] += 1
    out: list[dict[str, Any]] = []
    for label, bucket in buckets.items():
        out.append(
            {
                "segment": label,
                "accounts": int(bucket["accounts"]),
                "holds": int(bucket["hold"]),
                "watches": int(bucket["watch"]),
                "ok": int(bucket["ok"]),
            }
        )
    out.sort(key=lambda row: (-int(row["holds"]), -int(row["watches"]), str(row["segment"])))
    return out


def roll(
    db: Database, rows: list[dict[str, Any]], *, cents_keys: tuple[str, ...]
) -> list[dict[str, Any]]:
    """Any per-customer money report rolled up by segment, through the one rollup."""
    from demurly.domain.segments import roll_up, segment_map

    return roll_up(rows, segments=segment_map(db), cents_keys=cents_keys)
