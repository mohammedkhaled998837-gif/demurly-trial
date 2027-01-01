"""The month-end statements, for every account that has something to say.

Sending statements is the one piece of month-end work that is pure repetition: one
per account with a balance, each with its own ageing, and a total the accountant
ties to the ledger. Doing it by hand means the account somebody forgot is the one
that calls. This builds the whole set in one pass and says what is in it, so the
desk can check the list before anything leaves the building.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.domain.statement import statement
from demurly.store import organisation
from demurly.store.db import Database


def bulk_statements(
    db: Database,
    *,
    as_of: str,
    start_on: str | None = None,
    end_on: str | None = None,
    only_owing: bool = True,
    customer_code: str | None = None,
) -> dict[str, Any]:
    """One statement per account, with a roll-up the accountant can tie to the ledger.

    An account with nothing open and nothing in the window is left out unless asked
    for: a statement that says nothing is a letter the customer learns to ignore.
    """
    conn = db.connection
    wanted = None if customer_code is None else customer_code.strip().upper()
    statements: list[dict[str, Any]] = []
    for customer in organisation.list_customers(conn, active_only=False):
        code = str(customer["code"])
        if wanted is not None and code.upper() != wanted:
            continue
        account = statement(db, customer_code=code, as_of=as_of, start_on=start_on, end_on=end_on)
        owing = int(account["outstanding_cents"])
        activity = account["movements"] if start_on or end_on else []
        if only_owing and owing == 0 and not account["invoices"] and not activity:
            continue
        statements.append(
            {
                "customer": code,
                "movements": activity,
                "name": account.get("name", ""),
                "invoices": len(account["invoices"]),
                "outstanding_cents": owing,
                "outstanding": format_cents(owing),
                "disputed": account["disputed"],
                "disputed_cents": int(account["disputed_cents"]),
                "ageing": account["ageing"],
                "email": account.get("billing_email") or "",
            }
        )
    statements.sort(key=lambda row: (-int(row["outstanding_cents"]), str(row["customer"])))
    total = sum(int(row["outstanding_cents"]) for row in statements)
    return {
        "as_of": as_of,
        "window": [start_on, end_on],
        "only_owing": only_owing,
        "customer": wanted,
        "statements": statements,
        "count": len(statements),
        "outstanding_cents": total,
        "outstanding": format_cents(total),
        "missing_email": sum(1 for row in statements if not row["email"]),
        "disputed_cents": sum(int(row["disputed_cents"]) for row in statements),
    }


__all__ = ["bulk_statements"]
