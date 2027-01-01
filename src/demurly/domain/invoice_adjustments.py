"""Adjustments to an issued invoice: a credit note, or a write-off."""

from __future__ import annotations

from typing import Any

from demurly.domain.identifiers import require_text
from demurly.domain.invoice_guards import (
    positive_cents,
    require_issued,
    require_live_invoice,
    require_within,
)
from demurly.domain.invoices import invoice_view
from demurly.domain.payments import refresh_invoice_status
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import adjustments, audit, billing, receipts
from demurly.store.db import Database


def credit_invoice(
    db: Database,
    *,
    actor: str,
    number: str,
    issued_on: str,
    amount: str,
    reason: str,
    again: bool = False,
) -> dict[str, Any]:
    """Raise a credit note against an invoice, never beyond what it still owes.

    The same bill, day, amount and reason a second time is usually the same note typed
    twice, so it is refused unless ``again`` says that it is really another one.
    """
    cents = positive_cents(amount, label="a credit note")
    with db.transaction() as conn:
        invoice = billing.get_invoice(conn, number)
        require_live_invoice(invoice)
        require_issued(invoice, issued_on, option="--issued")
        settled = receipts.settled_cents(conn, int(invoice["id"]))
        remaining = int(invoice["total_cents"]) - settled
        require_within(remaining, cents, label="credit", invoice=invoice)
        justification = require_text(reason, field="reason", limit=500)
        twin = adjustments.standing_twin(
            conn,
            invoice_id=int(invoice["id"]),
            issued_on=issued_on,
            amount_cents=cents,
            reason=justification,
        )
        if twin is not None and not again:
            raise DemurlyError(
                ErrorCode.DUPLICATE,
                f"credit note #{twin} on {invoice['number']} already has this day, amount "
                "and reason. Add --again if it is another one.",
                field="again",
            )
        receipts.insert_credit_note(
            conn,
            invoice_id=int(invoice["id"]),
            issued_on=issued_on,
            amount_cents=cents,
            reason=justification,
            created_by=actor,
        )
        refresh_invoice_status(conn, int(invoice["id"]))
        audit.record(
            conn,
            actor=actor,
            action="invoice.credited",
            entity="invoice",
            entity_id=int(invoice["id"]),
            detail={"number": invoice["number"], "amount_cents": cents, "reason": justification},
        )
        return invoice_view(db, invoice["number"])


def write_off_invoice(
    db: Database,
    *,
    actor: str,
    number: str,
    written_on: str,
    amount: str,
    reason: str,
) -> dict[str, Any]:
    """Give up collecting part of an invoice, with the reason on the record.

    A write-off is not a credit note: a credit note says the charge was wrong, a
    write-off says the charge stands and the money will not arrive. They are
    reported apart for exactly that reason.
    """
    cents = positive_cents(amount, label="a write-off")
    with db.transaction() as conn:
        invoice = billing.get_invoice(conn, number)
        require_live_invoice(invoice)
        require_issued(invoice, written_on, option="--written-on")
        remaining = int(invoice["total_cents"]) - receipts.settled_cents(conn, int(invoice["id"]))
        require_within(remaining, cents, label="write-off", invoice=invoice)
        creator = audit.actor_of(
            conn, action="invoice.created", entity="invoice", entity_id=int(invoice["id"])
        )
        if creator is not None and creator == require_text(actor, field="actor"):
            raise DemurlyError(
                ErrorCode.INVOICE_STATE,
                f"invoice {invoice['number']} was raised by {creator}; giving up the money is "
                "a second person's decision",
                field="actor",
            )
        justification = require_text(reason, field="reason", limit=500)
        receipts.insert_write_off(
            conn,
            invoice_id=int(invoice["id"]),
            written_on=written_on,
            amount_cents=cents,
            reason=justification,
            created_by=actor,
        )
        refresh_invoice_status(conn, int(invoice["id"]))
        audit.record(
            conn,
            actor=actor,
            action="invoice.written_off",
            entity="invoice",
            entity_id=int(invoice["id"]),
            detail={"number": invoice["number"], "amount_cents": cents, "reason": justification},
        )
        return invoice_view(db, invoice["number"])


def reverse_credit_note(
    db: Database, *, actor: str, number: str, reversed_on: str, reason: str
) -> dict[str, Any]:
    """Withdraw the newest credit note on an invoice, keeping it on the record.

    A credit note that was raised in error is not deleted: it is withdrawn, with
    the day and the reason, so the invoice owes the money again and the ledger
    still shows that the note existed.
    """
    with db.transaction() as conn:
        invoice = billing.get_invoice(conn, number)
        note = receipts.open_credit_note(conn, int(invoice["id"]))
        if note is None:
            raise DemurlyError(
                ErrorCode.INVOICE_STATE,
                f"invoice {invoice['number']} has no credit note to reverse",
                field="number",
            )
        justification = require_text(reason, field="reason", limit=500)
        if reversed_on < note["issued_on"]:
            raise DemurlyError(
                ErrorCode.INVALID_DATE,
                f"Use invoice reverse-credit --reversed-on {note['issued_on']} or later.",
            )
        receipts.reverse_credit_note_row(
            conn, note_id=int(note["id"]), reversed_on=reversed_on, reason=justification
        )
        refresh_invoice_status(conn, int(invoice["id"]))
        audit.record(
            conn,
            actor=actor,
            action="invoice.credit_reversed",
            entity="invoice",
            entity_id=int(invoice["id"]),
            detail={
                "number": invoice["number"],
                "amount_cents": int(note["amount_cents"]),
                "reason": justification,
            },
        )
        return invoice_view(db, invoice["number"])


def reverse_write_off(
    db: Database, *, actor: str, number: str, reversed_on: str, reason: str
) -> dict[str, Any]:
    """Withdraw the newest write-off on an invoice, keeping it on the record."""
    with db.transaction() as conn:
        invoice = billing.get_invoice(conn, number)
        given_up = receipts.open_write_off(conn, int(invoice["id"]))
        if given_up is None:
            raise DemurlyError(
                ErrorCode.INVOICE_STATE,
                f"invoice {invoice['number']} has no write-off to reverse",
                field="number",
            )
        justification = require_text(reason, field="reason", limit=500)
        if reversed_on < given_up["written_on"]:
            raise DemurlyError(
                ErrorCode.INVALID_DATE,
                f"Use invoice reverse-write-off --reversed-on {given_up['written_on']} or later.",
            )
        receipts.reverse_write_off_row(
            conn, write_off_id=int(given_up["id"]), reversed_on=reversed_on, reason=justification
        )
        refresh_invoice_status(conn, int(invoice["id"]))
        audit.record(
            conn,
            actor=actor,
            action="invoice.write_off_reversed",
            entity="invoice",
            entity_id=int(invoice["id"]),
            detail={
                "number": invoice["number"],
                "amount_cents": int(given_up["amount_cents"]),
                "reason": justification,
            },
        )
        return invoice_view(db, invoice["number"])
