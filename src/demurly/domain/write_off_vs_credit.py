"""Two ways to take money off a bill, side by side."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def write_off_vs_credit(db: Database, *, months: int = 6) -> dict[str, Any]:
    """Credit notes and write-offs by month, with what share the desk gave up on.

    A credit note says the charge was wrong and a write-off says it stands but the
    money will not arrive, so the two moving in opposite directions is the desk telling
    two different stories about the same month. Reversed rows are left out of both,
    because a withdrawal puts the balance back and counting it would report the same
    pounds twice.
    """
    notes = fetch_all(
        db.connection,
        """
        SELECT substr(day, 1, 7) AS month,
               sum(event='credit_note') AS rows, -sum(cents) AS cents
        FROM money_events WHERE event IN ('credit_note','credit_reversal')
        GROUP BY month
        """,
        {},
    )
    offs = fetch_all(
        db.connection,
        """
        SELECT substr(day, 1, 7) AS month,
               sum(event='write_off') AS rows, -sum(cents) AS cents
        FROM money_events WHERE event IN ('write_off','write_off_reversal')
        GROUP BY month
        """,
        {},
    )
    by_note = {row["month"]: row for row in notes}
    by_off = {row["month"]: row for row in offs}
    seen = sorted(set(by_note) | set(by_off), reverse=True)[: max(months, 1)]
    months_out: list[dict[str, Any]] = []
    for month in seen:
        note = by_note.get(month)
        off = by_off.get(month)
        note_cents = int(note["cents"]) if note else 0
        off_cents = int(off["cents"]) if off else 0
        total = note_cents + off_cents
        months_out.append(
            {
                "month": month,
                "credit_notes": int(note["rows"]) if note else 0,
                "credited": format_cents(note_cents),
                "write_offs": int(off["rows"]) if off else 0,
                "written_off": format_cents(off_cents),
                "written_share": round(100.0 * off_cents / total, 1) if total else 0.0,
                "total": format_cents(total),
            }
        )
    return {
        "months": months_out,
        "count": len(months_out),
        "credited_cents": sum(int(by_note[m]["cents"]) for m in seen if m in by_note),
        "written_cents": sum(int(by_off[m]["cents"]) for m in seen if m in by_off),
        "credited": format_cents(sum(int(by_note[m]["cents"]) for m in seen if m in by_note)),
        "written_off": format_cents(sum(int(by_off[m]["cents"]) for m in seen if m in by_off)),
    }


__all__ = ["write_off_vs_credit"]
