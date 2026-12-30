"""Importing a bank's payment file: one row of money in, one receipt in the ledger.

A bank export is the evidence that money arrived, so each row becomes a real
payment with its reference, allocated the same way a hand-keyed payment is -
the invoice named in the row first, then the rest oldest due first. A row the
ledger refuses is reported with its line number and the rest still land, because
one bad row in a statement of two hundred is not a reason to key them by hand.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from demurly.domain.csv_rows import ImportReport, open_reader, run_rows
from demurly.domain.identifiers import require_text
from demurly.domain.payments import record_payment
from demurly.specs.enums import PaymentMethod
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import organisation, receipts
from demurly.store.db import Database

PAYMENT_COLUMNS = ("customer", "received_on", "amount", "method", "reference", "invoice")


def import_payments(db: Database, *, actor: str, path: Path) -> ImportReport:
    """Import payments from a CSV file, one receipt per row."""
    handle, reader = open_reader(path, PAYMENT_COLUMNS)
    try:
        report = run_rows(reader, lambda row: _record_row(db, actor=actor, row=row))
    finally:
        handle.close()
    return report


def _record_row(db: Database, *, actor: str, row: dict[str, Any]) -> None:
    invoice = (row.get("invoice") or "").strip()
    customer_code = (row.get("customer") or "").strip()
    reference = require_text((row.get("reference") or "").strip(), field="reference", limit=64)
    _refuse_a_second_import(db, customer_code=customer_code, reference=reference)
    record_payment(
        db,
        actor=actor,
        customer_code=customer_code,
        received_on=(row.get("received_on") or "").strip(),
        amount=(row.get("amount") or "").strip(),
        method=PaymentMethod.parse((row.get("method") or "").strip(), field="method"),
        reference=reference,
        invoice_number=invoice or None,
    )


def _refuse_a_second_import(db: Database, *, customer_code: str, reference: str) -> None:
    """The same bank line imported twice would count the money twice."""
    conn = db.connection
    customer = organisation.get_customer(conn, customer_code)
    existing = receipts.payment_with_reference(
        conn, customer_id=int(customer["id"]), reference=reference
    )
    if existing is not None:
        raise DemurlyError(
            ErrorCode.DUPLICATE,
            f"reference {reference!r} is already recorded for {customer['code']}",
            field="reference",
        )
