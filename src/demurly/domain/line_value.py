"""What one line on a bill is worth, by account."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def line_value(db: Database) -> dict[str, Any]:
    """Billed money per invoice line, per account, largest first.

    A line worth a hundred pounds is a clock that ran a week; one worth five is a fee
    somebody keyed. An account whose lines average five pounds is a hundred small
    decisions a month and a different desk from one that bills four lines a quarter.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT cu.code AS customer,
               count(l.id) AS lines,
               count(DISTINCT v.id) AS invoices,
               coalesce(sum(l.amount_cents), 0) AS cents
        FROM invoice_lines l
        JOIN invoices v ON v.id = l.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE v.status <> 'void'
        GROUP BY cu.id
        ORDER BY cents DESC, cu.code
        """,
        {},
    )
    accounts: list[dict[str, Any]] = []
    for row in rows:
        lines = int(row["lines"])
        cents = int(row["cents"])
        accounts.append(
            {
                "customer": row["customer"],
                "lines": lines,
                "invoices": int(row["invoices"]),
                "amount_cents": cents,
                "amount": format_cents(cents),
                "per_line": format_cents(round(cents / lines)) if lines else format_cents(0),
                "lines_per_invoice": round(lines / int(row["invoices"]), 1)
                if int(row["invoices"])
                else 0.0,
            }
        )
    total_lines = sum(int(row["lines"]) for row in accounts)
    total_cents = sum(int(row["amount_cents"]) for row in accounts)
    return {
        "accounts": accounts,
        "count": len(accounts),
        "lines": total_lines,
        "amount": format_cents(total_cents),
        "per_line": format_cents(round(total_cents / total_lines))
        if total_lines
        else format_cents(0),
    }


__all__ = ["line_value"]
