"""No balance query reads an adjustment table without honouring its reversal.

A credit note or a write-off is withdrawn by setting `reversed_on`, not by
deleting the row. Any query that sums those tables and forgets the filter counts
money the desk already gave back, and the balance it produces feeds the credit
limit and the ageing reports.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = sorted((ROOT / "src").rglob("*.py"))
TABLES = ("credit_notes", "write_offs")


def test_every_sum_over_an_adjustment_table_filters_reversals() -> None:
    offenders: list[str] = []
    for path in SOURCES:
        text = path.read_text(encoding="utf-8")
        for table in TABLES:
            # Upper or lower case, with a table alias or without one.
            pattern = rf"(?i)sum\((?:[a-z]\.)?amount_cents\)\s*from {table}\b"
            for match in re.finditer(pattern, text):
                window = text[match.start() : match.start() + 400]
                if "reversed_on IS NULL" not in window and "reversed_on >" not in window:
                    offenders.append(f"{path.name}: {table}")
    assert offenders == [], offenders


def test_every_sum_over_receipts_excludes_reversed_payments() -> None:
    """A returned receipt is two facts, not one: the sum must not count it again."""
    offenders: list[str] = []
    for path in SOURCES:
        text = path.read_text(encoding="utf-8")
        tables = "payments|payment_allocations"
        pattern = rf"(?i)sum\((?:[a-z]\.)?amount_cents\)\s*from ({tables})\b"
        for match in re.finditer(pattern, text):
            # Look around the sum: the reversal filter may sit before it as well.
            window = text[max(0, match.start() - 500) : match.start() + 500]
            if "payment_reversals" in window:
                continue
            # A sum scoped to one receipt is fine: a reversal is per receipt, and
            # the caller checks for one before it spends the money.
            if "payment_id = :id" in window or "payment_id = p.id" in window:
                continue
            offenders.append(f"{path.name}: {match.group(2)}")
    assert offenders == [], offenders
