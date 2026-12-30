"""Ageing bands: one definition of which days fall in which bucket."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents

Bands = tuple[tuple[int, int | None, str], ...]


def band_for(days: int, bands: Bands) -> str:
    """The label of the band the given day count falls in, last band as the catch-all."""
    for low, high, label in bands:
        if days >= low and (high is None or days <= high):
            return label
    return bands[-1][2]


def roll_bands(
    entries: list[dict[str, Any]],
    bands: Bands,
    *,
    band_key: str = "band",
    cents_key: str = "amount_cents",
    count_key: str = "count",
) -> list[dict[str, Any]]:
    """One row per band, in the order the bands were given, with what landed in each.

    A band nobody landed in is still a row: the desk reads a missing bucket as a zero,
    and a table that drops it makes the reader count the rows to find out.
    """
    buckets: dict[str, dict[str, Any]] = {
        label: {band_key: label, count_key: 0, cents_key: 0} for _low, _high, label in bands
    }
    for entry in entries:
        bucket = buckets.get(str(entry.get(band_key, "")))
        if bucket is None:
            continue
        bucket[count_key] = int(bucket[count_key]) + 1
        bucket[cents_key] = int(bucket[cents_key]) + int(entry.get(cents_key, 0) or 0)
    rows: list[dict[str, Any]] = []
    for _low, _high, label in bands:
        bucket = buckets[label]
        rows.append(
            {
                band_key: label,
                count_key: int(bucket[count_key]),
                "amount_cents": int(bucket[cents_key]),
                "amount": format_cents(int(bucket[cents_key])),
            }
        )
    return rows


__all__ = ["Bands", "band_for", "roll_bands"]
