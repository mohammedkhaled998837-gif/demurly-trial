"""The plumbing every CSV import shares.

One report shape, one row runner, one header check: an import that reports a bad
row by line and lets the good rows land should not be re-implemented per file.
"""

from __future__ import annotations

import csv
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from demurly.specs.errors import DemurlyError, ErrorCode


@dataclass
class ImportReport:
    """What an import accepted and what it refused, row by row."""

    accepted: int = 0
    rejected: list[dict[str, Any]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """True only when every row landed."""
        return not self.rejected

    def as_dict(self) -> dict[str, Any]:
        """Flat machine-readable form."""
        return {"accepted": self.accepted, "rejected": self.rejected, "ok": self.ok}


def run_rows(reader: csv.DictReader[str], handler: Callable[[dict[str, Any]], Any]) -> ImportReport:
    """Run one row at a time, recording a refused row instead of stopping the file."""
    report = ImportReport()
    for number, row in enumerate(reader, start=2):
        try:
            handler(row)
        except DemurlyError as error:
            report.rejected.append(
                {"line": number, "code": error.code.code, "detail": error.detail}
            )
            continue
        report.accepted += 1
    return report


def open_reader(path: Path, allowed: tuple[str, ...]) -> tuple[Any, csv.DictReader[str]]:
    """Open a CSV file and check its header against the columns an import accepts."""
    if not path.exists():
        raise DemurlyError(ErrorCode.NOT_FOUND, f"{path} does not exist", field="path")
    handle = path.open(newline="", encoding="utf-8-sig")
    reader = csv.DictReader(handle)
    if reader.fieldnames is None:
        handle.close()
        raise DemurlyError(ErrorCode.UNPARSEABLE_ROW, "the file has no header row", field="path")
    unknown = [name for name in reader.fieldnames if name not in allowed]
    if unknown:
        handle.close()
        raise DemurlyError(
            ErrorCode.UNKNOWN_COLUMN,
            f"unknown column(s): {', '.join(sorted(unknown))}",
            field="path",
        )
    return handle, reader


def row_text(row: dict[str, str], key: str) -> str:
    """One column of a row, trimmed, empty when absent."""
    return (row.get(key) or "").strip()


def refuse_overwrite(path: Path) -> None:
    """Never replace a file a desk may already have sent to an accountant."""
    if path.exists():
        raise DemurlyError(
            ErrorCode.DATABASE_EXISTS, f"{path} already exists; choose a new name", field="path"
        )


@contextmanager
def writer(path: Path, columns: tuple[str, ...]) -> Iterator[csv.DictWriter[str]]:
    """Open a new CSV for writing, refusing to replace one that already exists.

    Every export here has the same three duties: never overwrite, make the parent
    directory, and leave the file readable only by its owner. They live in one
    place so an export cannot forget one of them.
    """
    refuse_overwrite(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns))
        writer.writeheader()
        yield writer
    os.chmod(path, 0o600)
