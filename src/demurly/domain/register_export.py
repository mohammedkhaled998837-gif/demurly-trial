"""The registers out: customers, containers and bookings as the imports read them.

A desk moving to another ledger needs the book, the fleet and the bookings in a
shape it can read back in, so these exports write exactly the columns their
imports accept and nothing else.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from demurly.domain.csv_rows import writer as csv_writer
from demurly.store.db import Database

CUSTOMER_EXPORT_COLUMNS = (
    "code",
    "name",
    "billing_email",
    "payment_terms_days",
    "discount_bp",
    "credit_limit",
    "vat_rate",
    "vat_number",
    "interest_rate",
    "interest_grace_days",
    "claim_window_days",
    "active",
)

CONTAINER_EXPORT_COLUMNS = ("number", "type", "carrier", "owner")
BOOKING_EXPORT_COLUMNS = (
    "code",
    "customer",
    "carrier",
    "bl_number",
    "vessel",
    "voyage",
    "opened_on",
    "free_days_demurrage",
    "free_days_detention",
)


def export_customers(db: Database, *, path: Path) -> dict[str, Any]:
    """Write the customer book as the same CSV the import reads.

    A desk moving to another ledger, or handing its terms to an auditor, needs the
    book in the shape it can be read back in: every term the import understands,
    written the way a clerk would type it.
    """
    from demurly.domain.money import format_cents
    from demurly.store import organisation

    rows = organisation.list_customers(db.connection, active_only=False)
    written = 0
    with csv_writer(path, CUSTOMER_EXPORT_COLUMNS) as writer:
        for row in rows:
            writer.writerow(
                {
                    "code": row["code"],
                    "name": row["name"],
                    "billing_email": row["billing_email"] or "",
                    "payment_terms_days": row["payment_terms_days"],
                    "discount_bp": row["discount_bp"],
                    "credit_limit": format_cents(int(row["credit_limit_cents"])),
                    "vat_rate": f"{int(row['vat_bp']) / 100:g}",
                    "vat_number": row["vat_number"],
                    "interest_rate": f"{int(row['interest_bp']) / 100:g}",
                    "interest_grace_days": row["interest_grace_days"],
                    "claim_window_days": row["claim_window_days"],
                    "active": "yes" if int(row["active"]) else "no",
                }
            )
            written += 1
    return {"path": str(path), "rows": written}


def export_containers(db: Database, *, path: Path) -> dict[str, Any]:
    """Write the fleet in the shape the containers import reads."""
    from demurly.store import equipment

    rows = equipment.list_containers(db.connection)
    written = 0
    with csv_writer(path, CONTAINER_EXPORT_COLUMNS) as writer:
        for row in rows:
            writer.writerow(
                {
                    "number": row["number"],
                    "type": row["type_code"],
                    "carrier": row["carrier_code"],
                    "owner": row["owner_code"] or "",
                }
            )
            written += 1
    return {"path": str(path), "rows": written}


def export_bookings(db: Database, *, path: Path) -> dict[str, Any]:
    """Write the booking register in the shape the bookings import reads."""
    from demurly.store import bookings

    rows = bookings.list_bookings(db.connection)
    written = 0
    with csv_writer(path, BOOKING_EXPORT_COLUMNS) as writer:
        for row in rows:
            writer.writerow(
                {
                    "code": row["code"],
                    "customer": row["customer_code"],
                    "carrier": row["carrier_code"],
                    "bl_number": row["bl_number"],
                    "vessel": row["vessel"],
                    "voyage": row["voyage"],
                    "opened_on": row["opened_on"],
                    "free_days_demurrage": bookings.free_days_adjustment(
                        db.connection, booking_id=int(row["id"]), charge_kind="demurrage"
                    ),
                    "free_days_detention": bookings.free_days_adjustment(
                        db.connection, booking_id=int(row["id"]), charge_kind="detention"
                    ),
                }
            )
            written += 1
    return {"path": str(path), "rows": written}
