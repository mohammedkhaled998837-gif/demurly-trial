"""Output formatting: one table renderer and one JSON emitter.

Commands never print. They return a payload; this module decides how it looks.
Text output is tab-separated with a header row so it pipes into ``cut`` and
``awk`` without surprises; ``--json`` emits the payload untouched.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from typing import Any

import click


def table(rows: Iterable[Mapping[str, Any]], columns: list[str]) -> str:
    """Render rows as a header line plus tab-separated values."""
    lines = ["\t".join(columns)]
    for row in rows:
        lines.append("\t".join(_cell(row.get(column)) for column in columns))
    return "\n".join(lines)


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def emit(payload: Any, *, as_json: bool, text: str | None = None) -> None:
    """Print a payload as JSON or as the pre-rendered text."""
    if as_json:
        click.echo(json.dumps(payload, indent=2, sort_keys=False, default=str))
        return
    click.echo(text if text is not None else _flatten(payload))


def _flatten(payload: Any, prefix: str = "") -> str:
    if isinstance(payload, Mapping):
        lines = []
        for key, value in payload.items():
            label = f"{prefix}{key}"
            if isinstance(value, Mapping):
                lines.append(_flatten(value, prefix=f"{label}."))
            elif isinstance(value, list):
                lines.append(f"{label}:\t{len(value)} row(s)")
            else:
                lines.append(f"{label}:\t{_cell(value)}")
        return "\n".join(lines)
    if isinstance(payload, list):
        return "\n".join(_flatten(item, prefix) for item in payload)
    return _cell(payload)


def money_row(row: Mapping[str, Any], *fields: str) -> dict[str, Any]:
    """Copy a row, rendering the named cent fields as decimal strings."""
    from demurly.domain.money import format_cents

    rendered = dict(row)
    for field in fields:
        value = rendered.get(field)
        if isinstance(value, int):
            rendered[field] = format_cents(value)
    return rendered


def filters(payload: Mapping[str, Any], *keys: str) -> str:
    """The filter values a report was asked for, as trailing text lines.

    A report that answers for one customer must say so in the text as well as the
    JSON, or a reader cannot tell a narrowed answer from the whole book.
    """
    lines = []
    for key in keys:
        value = payload.get(key)
        if value is not None:
            lines.append(f"{key}\t{value}")
    return "" if not lines else "\n" + "\n".join(lines)


def unused_lines(payload: Mapping[str, Any]) -> str:
    """Money the customers on a reminder list already have with the desk, one line each."""
    return "".join(
        f"\n{row['customer']} has {row['on_account']} on account. Use {row['command']}."
        for row in payload["on_account"]
    )
