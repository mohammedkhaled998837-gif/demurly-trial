"""Two standing promises on one invoice: which one does the desk chase?"""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store.db import Database
from demurly.store.query import fetch_all


def duplicate_promises(db: Database) -> dict[str, Any]:
    """Invoices carrying more than one promise that is still standing.

    A second promise on the same bill is usually a colleague taking one by phone while
    the first is still on the file, and the desk then chases two dates for one debt.
    The report names the bill, both dates and who took each one.
    """
    rows = fetch_all(
        db.connection,
        """
        SELECT v.number AS invoice_number, cu.code AS customer_code, v.total_cents,
               p.id AS promise_id, p.promised_on, p.amount_cents, p.created_by, p.created_at
        FROM payment_promises p
        JOIN invoices v ON v.id = p.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE p.kept_on IS NULL AND p.broken_on IS NULL AND v.status <> 'void'
          AND p.invoice_id IN (
              SELECT invoice_id FROM payment_promises
              WHERE kept_on IS NULL AND broken_on IS NULL
              GROUP BY invoice_id HAVING count(*) > 1
          )
        ORDER BY v.number, p.promised_on, p.id
        """,
        {},
    )
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = str(row["invoice_number"])
        entry = grouped.setdefault(
            key,
            {
                "invoice": key,
                "customer": row["customer_code"],
                "invoice_cents": int(row["total_cents"]),
                "invoice_amount": format_cents(int(row["total_cents"])),
                "promises": [],
                "promised_cents": 0,
            },
        )
        promises = entry["promises"]
        promises.append(
            {
                "promise": int(row["promise_id"]),
                "promised_on": row["promised_on"],
                "amount": format_cents(int(row["amount_cents"])),
                "amount_cents": int(row["amount_cents"]),
                "taken_by": row["created_by"],
                "taken_at": row["created_at"],
            }
        )
        entry["promised_cents"] = int(entry["promised_cents"]) + int(row["amount_cents"])
    doubles = list(grouped.values())
    for entry in doubles:
        entry["promised_amount"] = format_cents(int(entry["promised_cents"]))
        entry["over_cents"] = max(0, int(entry["promised_cents"]) - int(entry["invoice_cents"]))
        entry["over"] = format_cents(int(entry["over_cents"]))
        entry["promises"] = sorted(entry["promises"], key=lambda item: str(item["promised_on"]))
    doubles.sort(key=lambda entry: (-int(entry["over_cents"]), str(entry["invoice"])))
    by_customer: dict[str, dict[str, Any]] = {}
    for entry in doubles:
        bucket = by_customer.setdefault(
            str(entry["customer"]), {"customer": str(entry["customer"]), "invoices": 0}
        )
        bucket["invoices"] = int(bucket["invoices"]) + 1
    customers = [
        {"customer": bucket["customer"], "invoices": bucket["invoices"]}
        for bucket in by_customer.values()
    ]
    customers.sort(key=lambda row: (-int(row["invoices"]), str(row["customer"])))
    return {
        "invoices": doubles,
        "count": len(doubles),
        "promises": sum(len(entry["promises"]) for entry in doubles),
        "over_cents": sum(int(entry["over_cents"]) for entry in doubles),
        "over": format_cents(sum(int(entry["over_cents"]) for entry in doubles)),
        "by_customer": customers,
    }


__all__ = ["duplicate_promises"]
