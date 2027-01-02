"""Receipts: recording money in, and marking a receipt as returned.

A receipt is never deleted. Money that arrived and then bounced is two facts, not
one, so a reversal is its own row and every figure that counts money ignores the
receipts that carry one.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.balances import invoice_due_cents
from demurly.domain.identifiers import require_text
from demurly.domain.money import format_cents, parse_cents
from demurly.specs.enums import InvoiceStatus, PaymentMethod
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, billing, cheques, invoice_balances, organisation, receipts
from demurly.store.db import Database


def refresh_invoice_status(conn: Any, invoice_id: int) -> None:
    invoice = billing.get_invoice_by_id(conn, invoice_id)
    paid = invoice_balances.paid_cents(conn, invoice_id)
    credited = receipts.credited_cents(conn, invoice_id)
    written = receipts.written_off_cents(conn, invoice_id)
    total = int(invoice["total_cents"])
    if invoice["status"] == InvoiceStatus.VOID.value:
        return
    if paid >= total:
        billing.set_invoice_status(conn, invoice_id, InvoiceStatus.PAID)
    elif written > 0 and paid + credited + written >= total:
        billing.set_invoice_status(conn, invoice_id, InvoiceStatus.WRITTEN_OFF)
    elif paid + credited >= total:
        billing.set_invoice_status(conn, invoice_id, InvoiceStatus.CREDITED)
    elif paid > 0 or credited > 0 or written > 0:
        billing.set_invoice_status(conn, invoice_id, InvoiceStatus.PARTIALLY_PAID)
    else:
        billing.set_invoice_status(conn, invoice_id, InvoiceStatus.ISSUED)


def record_payment(
    db: Database,
    *,
    actor: str,
    customer_code: str,
    received_on: str,
    amount: str,
    method: PaymentMethod,
    reference: str,
    invoice_number: str | None = None,
    allow_credit: bool = False,
) -> dict[str, Any]:
    """Receive money, allocating a named invoice first and the rest oldest due first.

    Money beyond what the customer owes is refused by default: an overpayment is
    usually a keying mistake. With ``allow_credit`` it is accepted and held on
    account as a deposit, to be applied to a later invoice with ``apply_credit``.
    """
    cents = parse_cents(amount, field="amount")
    if cents <= 0:
        raise DemurlyError(ErrorCode.INVALID_VALUE, "a payment must be positive", field="amount")
    with db.transaction() as conn:
        customer = organisation.get_customer(conn, customer_code)
        customer_id = int(customer["id"])
        _refuse_overpayment(conn, customer, cents, allow_credit=allow_credit)
        payment_id = receipts.insert_payment(
            conn,
            customer_id=customer_id,
            received_on=received_on,
            amount_cents=cents,
            method=method,
            reference=reference,
        )
        remaining = cents
        allocations: list[dict[str, Any]] = []
        open_invoices = invoice_balances.open_invoices_for_customer(conn, customer_id)
        if invoice_number is not None:
            named = _named_invoice(conn, customer, invoice_number)
            remaining, applied = _allocate(conn, payment_id, named, remaining)
            allocations.append({"invoice": named["number"], "amount_cents": applied})
            open_invoices = [row for row in open_invoices if int(row["id"]) != int(named["id"])]
        for invoice in open_invoices:
            if remaining == 0:
                break
            remaining, applied = _allocate(conn, payment_id, invoice, remaining)
            if applied:
                allocations.append({"invoice": invoice["number"], "amount_cents": applied})
        # A part of a plan that the money covers is settled in the same
        # transaction, so the register never reads as a broken agreement the desk
        # has already been paid for.
        from demurly.domain.instalments import settle_from_payment

        settled_parts = settle_from_payment(
            db, customer_id=customer_id, amount_cents=cents, paid_on=received_on
        )
        conn.executemany(
            "INSERT INTO settled_parts(payment_id,part_id,settled_on) VALUES(?,?,?)",
            [(payment_id, part, received_on) for part in settled_parts["settled"]],
        )
        # A promise the money has answered is kept in the same transaction, so the
        # desk never chases a customer who has already paid.
        from demurly.domain.promises import keep_from_payment

        promises_kept = keep_from_payment(db, customer_id=customer_id, paid_on=received_on)
        audit.record(
            conn,
            actor=actor,
            action="payment.received",
            entity="payment",
            entity_id=payment_id,
            detail={"customer": customer["code"], "amount_cents": cents, "method": method.value},
        )
        return {
            "payment": receipts.get_payment(conn, payment_id),
            "allocations": allocations,
            "unallocated_cents": remaining,
            "credit_balance_cents": receipts.credit_balance_cents(conn, customer_id),
            "instalments_settled": settled_parts["settled"],
            "promises_kept": promises_kept["kept"],
        }


def _refuse_overpayment(
    conn: Any, customer: dict[str, Any], cents: int, *, allow_credit: bool
) -> None:
    """Refuse money beyond what the customer owes, unless it is taken on account."""
    if allow_credit:
        return
    outstanding = invoice_balances.outstanding_cents(conn, int(customer["id"]))
    if cents > outstanding:
        raise DemurlyError(
            ErrorCode.INVOICE_OVERPAID,
            f"payment {format_cents(cents)} exceeds the outstanding "
            f"{format_cents(outstanding)} of {customer['code']}",
            field="amount",
        )


def _named_invoice(conn: Any, customer: dict[str, Any], invoice_number: str) -> dict[str, Any]:
    """The invoice the payment names, refused when it is another customer's or closed."""
    named = billing.get_invoice(conn, invoice_number)
    if int(named["customer_id"]) != int(customer["id"]):
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"invoice {named['number']} belongs to another customer",
            field="invoice",
        )
    due = invoice_due_cents(conn, int(named["id"]))
    if named["status"] == InvoiceStatus.VOID.value or due <= 0:
        raise DemurlyError(
            ErrorCode.INVOICE_STATE,
            f"invoice {named['number']} is {named['status']} and owes {format_cents(max(0, due))}",
            field="invoice",
        )
    return named


def _allocate(
    conn: Any, payment_id: int, invoice: dict[str, Any], remaining: int
) -> tuple[int, int]:
    """Put as much of what is left onto one invoice, and say what that took."""
    due = invoice_due_cents(conn, int(invoice["id"]))
    if due <= 0:
        return remaining, 0
    applied = min(due, remaining)
    receipts.insert_allocation(
        conn,
        initial=True,
        payment_id=payment_id,
        invoice_id=int(invoice["id"]),
        amount_cents=applied,
    )
    refresh_invoice_status(conn, int(invoice["id"]))
    return remaining - applied, applied


def reverse_payment(
    db: Database,
    *,
    actor: str,
    payment_id: int,
    reversed_on: str,
    reason: str,
) -> dict[str, Any]:
    """Mark a receipt as returned, restoring the invoices it had settled.

    The receipt and its allocations stay in the ledger: a bounced cheque is a
    fact about the money, not a mistake to delete. What changes is that the
    allocations stop counting, so the invoices go back to owing what they owed.
    """
    with db.transaction() as conn:
        payment = receipts.get_payment(conn, payment_id)
        if receipts.reversal_for(conn, payment_id) is not None:
            raise DemurlyError(
                ErrorCode.PAYMENT_STATE,
                f"payment #{payment_id} was already reversed",
                field="payment",
            )
        if reversed_on < payment["received_on"]:
            raise DemurlyError(
                ErrorCode.INVALID_DATE,
                f"Payment #{payment_id} arrived on {payment['received_on']}. "
                "Use payment reverse --reversed-on on or after receipt.",
                field="reversed_on",
            )
        allocations = receipts.allocations_for_payment(conn, payment_id)
        conn.execute(
            """UPDATE instalments SET settled_on=NULL WHERE id IN
            (SELECT part_id FROM settled_parts WHERE payment_id=? AND reversed_on IS NULL)""",
            (payment_id,),
        )
        conn.execute(
            "UPDATE settled_parts SET reversed_on=? WHERE payment_id=?", (reversed_on, payment_id)
        )
        receipts.insert_payment_reversal(
            conn,
            payment_id=payment_id,
            reversed_on=reversed_on,
            reason=reason,
            created_by=actor,
        )
        for allocation in allocations:
            refresh_invoice_status(conn, int(allocation["invoice_id"]))
        cheque = cheques.return_cleared(
            conn, payment=payment, returned_on=reversed_on, reason=reason
        )
        if cheque is not None:
            audit.record(
                conn,
                actor=actor,
                action="cheque.bounced",
                entity="customer",
                entity_id=int(payment["customer_id"]),
                detail={"cheque": cheque, "reason": reason, "on": reversed_on},
            )
        audit.record(
            conn,
            actor=actor,
            action="payment.reversed",
            entity="payment",
            entity_id=payment_id,
            detail={
                "customer": payment["customer_code"],
                "amount_cents": int(payment["amount_cents"]),
                "reason": reason,
                "released_invoices": [row["invoice_number"] for row in allocations],
            },
        )
        return {
            "payment": receipts.get_payment(conn, payment_id),
            "reversal": receipts.reversal_for(conn, payment_id),
            "cheque_returned": cheque,
            "released_invoices": [row["invoice_number"] for row in allocations],
        }


def unapply_payment(
    db: Database,
    *,
    actor: str,
    payment_id: int,
    invoice_number: str,
    reason: str,
) -> dict[str, Any]:
    """Take one receipt off one invoice, leaving the money where it is.

    Money put against the wrong bill is a keying mistake, and reversing the whole
    receipt to fix it takes the money off every other invoice it paid. The receipt
    stays; only the line pointing it at the wrong invoice goes, and the invoice goes
    back to owing what it owed.
    """
    justification = require_text(reason, field="reason", limit=500)
    mover = require_text(actor, field="actor")
    with db.transaction() as conn:
        payment = receipts.get_payment(conn, payment_id)
        if receipts.reversal_for(conn, payment_id) is not None:
            raise DemurlyError(
                ErrorCode.PAYMENT_STATE,
                f"payment #{payment_id} was reversed; there is nothing left to take off",
                field="payment",
            )
        wanted = str(invoice_number).strip().upper()
        # A receipt applied in two goes has two lines on the same invoice.
        applied = [
            row
            for row in receipts.allocations_for_payment(conn, payment_id)
            if str(row["invoice_number"]).upper() == wanted
        ]
        if not applied:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"payment #{payment_id} is not applied to {invoice_number}",
                field="invoice",
            )
        for row in applied:
            receipts.drop_allocation(conn, allocation_id=int(row["id"]))
        number = applied[0]["invoice_number"]
        amount_cents = sum(int(row["amount_cents"]) for row in applied)
        refresh_invoice_status(conn, int(applied[0]["invoice_id"]))
        audit.record(
            conn,
            actor=mover,
            action="payment.unapplied",
            entity="payment",
            entity_id=payment_id,
            detail={
                "customer": payment["customer_code"],
                "invoice": number,
                "amount_cents": amount_cents,
                "reason": justification,
            },
        )
        return {
            "payment": receipts.get_payment(conn, payment_id),
            "invoice": number,
            "amount": format_cents(amount_cents),
            "remaining_unapplied_cents": receipts.unallocated_for_payment(conn, payment_id),
        }
