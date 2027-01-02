"""What an upgraded ledger could not recover, in the words the desk reads."""

from __future__ import annotations

import sqlite3


def history_gaps(conn: sqlite3.Connection) -> list[str]:
    """One warning for each kind of history that an older file never stored."""
    warnings: list[str] = []
    undated = conn.execute("""SELECT (SELECT count(*) FROM invoices WHERE status='void'
        AND voided_on IS NULL)+(SELECT count(*) FROM payment_allocations
        WHERE applied_on IS NULL)+(SELECT count(*) FROM cheque_history
        WHERE settled_on IS NULL)+(SELECT count(*) FROM released_allocations
        WHERE applied_on IS NULL)""").fetchone()[0]
    if undated:
        warnings.append(
            f"Missing audit dates for {undated} money events. "
            "Undated events omitted from dated movements."
        )
    if conn.execute("SELECT 1 FROM period_terms WHERE tiers_json IS NULL").fetchone():
        warnings.append(
            "Missing original tariff tiers after a legacy revision. "
            "Check the pre-revision backup before correcting those periods."
        )
    if conn.execute("""SELECT 1 FROM invoices v WHERE v.status='void'
            AND NOT EXISTS (SELECT 1 FROM archived_lines WHERE invoice_id=v.id)
            """).fetchone():
        warnings.append("Legacy void has no saved invoice lines. Only the header totals survive.")
    return warnings


__all__ = ["history_gaps"]
