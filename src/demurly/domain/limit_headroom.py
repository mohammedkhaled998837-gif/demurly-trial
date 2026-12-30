"""Accounts running close to the limit the desk gave them."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def limit_headroom(db: Database) -> dict[str, Any]:
    """Live accounts sorted by how little room is left under their limit.

    The limit is how much money the desk will carry, and the headroom is how much of
    that decision is still unused. An account at ninety per cent is one invoice away
    from a refused bill, and the desk should hear about it before the invoice rather
    than after the refusal.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT cu.code AS customer_code, cu.name AS customer_name, cu.credit_limit_cents,
               COALESCE((
                   SELECT SUM(v.total_cents
                              - COALESCE((SELECT SUM(a.amount_cents) FROM payment_allocations a
                                          JOIN payments p ON p.id = a.payment_id
                                          WHERE a.invoice_id = v.id
                                            AND p.id NOT IN (SELECT payment_id
                                                             FROM payment_reversals)), 0)
                              - COALESCE((SELECT SUM(c.amount_cents) FROM credit_notes c
                                          WHERE c.invoice_id = v.id AND c.reversed_on IS NULL), 0)
                              - COALESCE((SELECT SUM(w.amount_cents) FROM write_offs w
                                          WHERE w.invoice_id = v.id AND w.reversed_on IS NULL), 0))
                   FROM invoices v
                   WHERE v.customer_id = cu.id AND v.status <> 'void'
               ), 0) AS outstanding_cents
        FROM customers cu
        WHERE cu.credit_limit_cents > 0 AND cu.active = 1
        ORDER BY cu.code
        """,
        {},
    )
    accounts: list[dict[str, Any]] = []
    for row in rows:
        limit = int(row["credit_limit_cents"])
        outstanding = max(0, int(row["outstanding_cents"] or 0))
        headroom = limit - outstanding
        accounts.append(
            {
                "customer": row["customer_code"],
                "name": row["customer_name"],
                "limit_cents": limit,
                "limit": format_cents(limit),
                "outstanding_cents": outstanding,
                "outstanding": format_cents(outstanding),
                "headroom_cents": headroom,
                "headroom": format_cents(headroom),
                "used_share": round(100.0 * outstanding / limit, 1) if limit else 0.0,
                "over_limit": headroom < 0,
            }
        )
    accounts.sort(key=lambda entry: -float(entry["used_share"]))
    tight = [entry for entry in accounts if float(entry["used_share"]) >= 80]
    return {
        "accounts": accounts,
        "count": len(accounts),
        "tight": len(tight),
        "over_limit": sum(1 for entry in accounts if entry["over_limit"]),
        "headroom_cents": sum(int(entry["headroom_cents"]) for entry in accounts),
        "headroom": format_cents(sum(int(entry["headroom_cents"]) for entry in accounts)),
    }


__all__ = ["limit_headroom"]
