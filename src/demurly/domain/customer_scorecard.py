"""One line per account: what it was billed, what is still due, what it promised."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store import invoice_balances
from demurly.store.db import Database
from demurly.store.query import fetch_all


def customer_scorecard(db: Database) -> dict[str, Any]:
    """Every account with its billed money, its open balance and its promises.

    The balance comes from the same helper the invoice screens use, so a reversed
    receipt moves this line too. "Settled" is what is no longer due rather than what
    was received: a credit note takes money off the bill without any money arriving,
    and the two are the same thing to an account that is being read at a glance.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT cu.id, cu.code, cu.name, cu.credit_limit_cents,
               count(v.id) AS invoices,
               coalesce(sum(v.total_cents), 0) AS billed_cents
        FROM customers cu
        LEFT JOIN invoices v ON v.customer_id = cu.id AND v.status <> 'void'
        GROUP BY cu.id
        ORDER BY billed_cents DESC, cu.code
        """,
        {},
    )
    promise_rows = fetch_all(
        db.connection,
        """
        SELECT v.customer_id,
               count(*) AS promises,
               sum(CASE WHEN p.kept_on IS NOT NULL THEN 1 ELSE 0 END) AS kept,
               sum(CASE WHEN p.broken_on IS NOT NULL THEN 1 ELSE 0 END) AS broken
        FROM payment_promises p
        JOIN invoices v ON v.id = p.invoice_id
        WHERE v.status <> 'void'
        GROUP BY v.customer_id
        """,
        {},
    )
    promises = {int(row["customer_id"]): row for row in promise_rows}
    conn = db.connection
    accounts: list[dict[str, Any]] = []
    for row in rows:
        billed = int(row["billed_cents"])
        open_cents = invoice_balances.outstanding_cents(conn, int(row["id"]))
        promise = promises.get(int(row["id"]))
        kept = int(promise["kept"]) if promise else 0
        broken = int(promise["broken"]) if promise else 0
        settled = kept + broken
        limit = int(row["credit_limit_cents"] or 0)
        accounts.append(
            {
                "customer": row["code"],
                "name": row["name"],
                "invoices": int(row["invoices"]),
                "billed_cents": billed,
                "billed": format_cents(billed),
                "open_cents": open_cents,
                "open": format_cents(open_cents),
                "settled": format_cents(max(billed - open_cents, 0)),
                "promises": int(promise["promises"]) if promise else 0,
                "kept_share": round(100.0 * kept / settled, 1) if settled else 0.0,
                "over_limit": bool(limit) and open_cents > limit,
            }
        )
    return {
        "accounts": accounts,
        "count": len(accounts),
        "billed_cents": sum(int(row["billed_cents"]) for row in accounts),
        "open_cents": sum(int(row["open_cents"]) for row in accounts),
        "billed": format_cents(sum(int(row["billed_cents"]) for row in accounts)),
        "open": format_cents(sum(int(row["open_cents"]) for row in accounts)),
    }


__all__ = ["customer_scorecard"]
