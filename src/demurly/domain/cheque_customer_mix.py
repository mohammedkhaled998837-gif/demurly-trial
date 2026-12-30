"""How much of each account's money arrives on paper."""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def cheque_customer_mix(db: Database) -> dict[str, Any]:
    """Cheque money against receipt money for each account.

    An account paying half its bill in paper is one the desk is carrying until the
    cheque clears, and the share says which accounts to chase for a transfer instead.
    Reversed receipts and cancelled cheques are left out, because neither is money that
    arrived or is going to.
    """
    cheques = fetch_all(
        db.connection,
        """
        SELECT customer_id,
               count(*) AS cheques,
               coalesce(sum(amount_cents), 0) AS cents
        FROM cheques
        WHERE status <> 'cancelled'
        GROUP BY customer_id
        """,
        {},
    )
    receipts = fetch_all(
        db.connection,
        """
        SELECT p.customer_id,
               count(*) AS receipts,
               coalesce(sum(p.amount_cents), 0) AS cents
        FROM payments p
        LEFT JOIN payment_reversals r ON r.payment_id = p.id
        WHERE r.id IS NULL
        GROUP BY p.customer_id
        """,
        {},
    )
    customers = fetch_all(
        db.connection,
        """
        SELECT id, code FROM customers ORDER BY code
        """,
        {},
    )
    by_cheque = {int(row["customer_id"]): row for row in cheques}
    by_receipt = {int(row["customer_id"]): row for row in receipts}
    accounts: list[dict[str, Any]] = []
    for customer in customers:
        key = int(customer["id"])
        cheque = by_cheque.get(key)
        receipt = by_receipt.get(key)
        cheque_cents = int(cheque["cents"]) if cheque else 0
        receipt_cents = int(receipt["cents"]) if receipt else 0
        total = cheque_cents + receipt_cents
        if total == 0:
            continue
        accounts.append(
            {
                "customer": customer["code"],
                "cheques": int(cheque["cheques"]) if cheque else 0,
                "cheque_cents": cheque_cents,
                "cheque_money": format_cents(cheque_cents),
                "receipts": int(receipt["receipts"]) if receipt else 0,
                "receipt_cents": receipt_cents,
                "receipt_money": format_cents(receipt_cents),
                "paper_share": round(100.0 * cheque_cents / total, 1),
            }
        )
    accounts.sort(key=lambda row: (-float(row["paper_share"]), str(row["customer"])))
    cheque_total = sum(int(row["cheque_cents"]) for row in accounts)
    all_money = cheque_total + sum(int(row["receipt_cents"]) for row in accounts)
    return {
        "accounts": accounts,
        "count": len(accounts),
        "cheque_cents": cheque_total,
        "paper_share": round(100.0 * cheque_total / all_money, 1) if all_money else 0.0,
    }


__all__ = ["cheque_customer_mix"]
