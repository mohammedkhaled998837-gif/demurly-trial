"""Reading a tariff table in, and writing a tariff record out.

Both tariff commands take the same table, one from a file and one inline, and
both print the same summary line, so both live here instead of in each of them.
"""

from __future__ import annotations

import json
from pathlib import Path

import click


def read_tiers(path: Path | None, inline: str | None) -> list[dict[str, object]]:
    if path is not None:
        payload = json.loads(path.read_text(encoding="utf-8"))
    elif inline is not None:
        payload = json.loads(inline)
    else:
        raise click.UsageError("pass --tiers-file or --tiers with a JSON tier table")
    if not isinstance(payload, list):
        raise click.UsageError("the tier table must be a JSON list")
    return payload


def tariff_line(record: dict[str, object]) -> str:
    """The one-line summary every tariff command prints."""
    head = record.get("customer_code") or record["carrier_code"]
    since = f"\tfrom {record['from']}" if record.get("from") else ""
    return (
        f"{head}\t{record['type_code']}\t{record['charge_kind']}\t"
        f"free {record['free_days']}d\t{record['day_basis']}{since}"
    )
