"""One receipt in full: what arrived, where it went, and what is still free.

A clerk answering "where did this payment go" needs the allocations with the
invoice numbers, the part still on account, and whether the receipt was later
reversed. That is one read, so it lives here rather than being reassembled at
each call site.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents
from demurly.store import receipts
from demurly.store.db import Database


def payment_view(db: Database, payment_id: int) -> dict[str, Any]:
    """The receipt with its allocations, what is left, and any reversal."""
    conn = db.connection
    payment = receipts.get_payment(conn, payment_id)
    allocations = receipts.allocations_for_payment(conn, payment_id)
    reversal = receipts.reversal_for(conn, payment_id)
    allocated = sum(int(row["amount_cents"]) for row in allocations)
    remaining = int(payment["amount_cents"]) - allocated
    available = 0 if reversal is not None else remaining
    return {
        "payment": {
            **payment,
            "amount": format_cents(int(payment["amount_cents"])),
        },
        "allocations": [
            {
                "invoice": row["invoice_number"],
                "amount_cents": int(row["amount_cents"]),
                "amount": format_cents(int(row["amount_cents"])),
            }
            for row in allocations
        ],
        "allocated_cents": allocated,
        "allocated": format_cents(allocated),
        "remaining_cents": remaining,
        "remaining": format_cents(remaining),
        # A reversed receipt holds nothing a desk can apply, whatever was left on it.
        "available_cents": available,
        "available": format_cents(available),
        "reversed_on": None if reversal is None else reversal["reversed_on"],
        "reversal_reason": None if reversal is None else reversal["reason"],
    }
