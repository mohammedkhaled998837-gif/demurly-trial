"""Applying a receipt that is sitting on account to an open invoice.

A deposit is money that arrived before the invoice did; applying it moves the
credit onto the invoice without recording a second receipt.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.domain.invoice_guards import positive_cents
from demurly.domain.money import format_cents
from demurly.domain.payments import refresh_invoice_status
from demurly.specs.enums import InvoiceStatus
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, billing, invoice_balances, receipts
from demurly.store.db import Database
from demurly.store.money_days import movements, on_account


def unused_money(conn: sqlite3.Connection, *, as_of: str, owing: set[str]) -> list[dict[str, Any]]:
    """The customers among ``owing`` whose own money lies with the desk, and how to use it.

    A customer who paid a bill that was later corrected owes the new bill and holds the
    credit of the old one. A reminder that names only the first asks for money the desk
    already has.
    """
    held = on_account(movements(conn, end=as_of))
    return [
        {
            "customer": code,
            "on_account": format_cents(held[code]),
            "on_account_cents": held[code],
            "command": f"payment settle --customer {code} --actor CLERK",
        }
        for code in sorted(owing)
        if held.get(code, 0) > 0
    ]


def apply_credit(
    db: Database,
    *,
    actor: str,
    payment_id: int,
    invoice_number: str | None = None,
    amount: str | None = None,
) -> dict[str, Any]:
    """Apply a receipt sitting on account to an invoice, named or the oldest open one."""
    with db.transaction() as conn:
        payment = receipts.get_payment(conn, payment_id)
        if receipts.reversal_for(conn, payment_id) is not None:
            raise DemurlyError(
                ErrorCode.PAYMENT_STATE,
                f"payment #{payment_id} was reversed and holds no credit",
                field="payment",
            )
        available = receipts.unallocated_for_payment(conn, payment_id)
        if available <= 0:
            raise DemurlyError(
                ErrorCode.PAYMENT_STATE,
                f"payment #{payment_id} is fully allocated",
                field="payment",
            )
        invoice = (
            billing.get_invoice(conn, invoice_number)
            if invoice_number is not None
            else _oldest_open(conn, int(payment["customer_id"]), payment_id)
        )
        if int(invoice["customer_id"]) != int(payment["customer_id"]):
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"invoice {invoice['number']} belongs to another customer",
                field="invoice",
            )
        due = int(invoice["total_cents"]) - receipts.settled_cents(conn, int(invoice["id"]))
        if invoice["status"] == InvoiceStatus.VOID.value or due <= 0:
            raise DemurlyError(
                ErrorCode.INVOICE_STATE,
                f"invoice {invoice['number']} is {invoice['status']} and owes "
                f"{format_cents(max(0, due))}",
                field="invoice",
            )
        wanted = positive_cents(amount, label="an applied credit") if amount else available
        if wanted > available:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"payment #{payment_id} holds only {format_cents(available)} of credit",
                field="amount",
            )
        applied = min(due, wanted)
        _allocate(conn, payment_id=payment_id, invoice_id=int(invoice["id"]), cents=applied)
        audit.record(
            conn,
            actor=actor,
            action="payment.applied",
            entity="payment",
            entity_id=payment_id,
            detail={
                "invoice": invoice["number"],
                "amount_cents": applied,
                "left_cents": available - applied,
            },
        )
        return {
            "payment": receipts.get_payment(conn, payment_id),
            "invoice": billing.get_invoice_by_id(conn, int(invoice["id"])),
            "applied_cents": applied,
            "left_cents": available - applied,
        }


def _oldest_open(conn: Any, customer_id: int, payment_id: int) -> dict[str, Any]:
    """The invoice this credit should land on when the caller named none."""
    row = invoice_balances.oldest_open_invoice(conn, customer_id)
    if row is None:
        raise DemurlyError(
            ErrorCode.INVOICE_STATE,
            f"payment #{payment_id} has no open invoice to be applied to",
            field="payment",
        )
    return row


def _allocate(conn: Any, *, payment_id: int, invoice_id: int, cents: int) -> None:
    """Put credit on an invoice and bring the invoice's status up to date."""
    receipts.insert_allocation(
        conn, payment_id=payment_id, invoice_id=invoice_id, amount_cents=cents
    )
    refresh_invoice_status(conn, invoice_id)


def settle_account(
    db: Database, *, actor: str, customer_code: str, dry_run: bool = False
) -> dict[str, Any]:
    """Apply every credit a customer holds to their open invoices, oldest first.

    This is the end-of-day sweep a cashier runs before a statement goes out: the
    money is already in the bank, and leaving it on account while an invoice sits
    open makes the customer look late and the desk look slow. The credits are
    spent oldest first and each invoice takes only what it still owes, so a
    receipt that is larger than one invoice spills onto the next one.

    With ``dry_run`` the plan is computed and returned but nothing is written,
    which is how a cashier checks the sweep before letting it touch the ledger.
    """
    from demurly.store import organisation

    conn = db.connection
    customer = organisation.get_customer(conn, customer_code)
    customer_id = int(customer["id"])
    credits = _unapplied_for_customer(conn, customer_id)
    plan = _plan(conn, customer_id, credits)
    if dry_run:
        return _settlement(customer["code"], plan, credits, dry_run=True)
    with db.transaction() as conn:
        for item in plan:
            _allocate(
                conn,
                payment_id=int(item["payment"]),
                invoice_id=int(item["invoice_id"]),
                cents=int(item["amount_cents"]),
            )
            audit.record(
                conn,
                actor=actor,
                action="payment.applied",
                entity="payment",
                entity_id=int(item["payment"]),
                detail={
                    "invoice": item["invoice"],
                    "amount_cents": int(item["amount_cents"]),
                    "swept": True,
                },
            )
    return _settlement(customer["code"], plan, credits, dry_run=False)


def _plan(conn: Any, customer_id: int, credits: list[tuple[int, int]]) -> list[dict[str, Any]]:
    """Where each credit would land, oldest invoice first, without writing anything."""
    allocations: list[dict[str, Any]] = []
    for payment_id, available in credits:
        remaining = available
        for invoice in invoice_balances.open_invoices_for_customer(conn, customer_id):
            if remaining <= 0:
                break
            due = (
                int(invoice["total_cents"])
                - int(invoice["paid_cents"])
                - int(invoice["credited_cents"])
                - int(invoice["written_off_cents"])
            )
            if due <= 0:
                continue
            cents = min(due, remaining)
            allocations.append(
                {
                    "payment": payment_id,
                    "invoice_id": int(invoice["id"]),
                    "invoice": invoice["number"],
                    "amount_cents": cents,
                    "amount": format_cents(cents),
                }
            )
            remaining -= cents
    return allocations


def _settlement(
    customer_code: str,
    plan: list[dict[str, Any]],
    credits: list[tuple[int, int]],
    *,
    dry_run: bool,
) -> dict[str, Any]:
    """The answer the sweep gives, whether or not it wrote anything."""
    applied = sum(int(item["amount_cents"]) for item in plan)
    held = sum(available for _payment, available in credits)
    return {
        "customer": customer_code,
        "dry_run": dry_run,
        "allocations": [
            {
                "payment": int(item["payment"]),
                "invoice": item["invoice"],
                "amount_cents": int(item["amount_cents"]),
                "amount": item["amount"],
            }
            for item in plan
        ],
        "applied_cents": applied,
        "applied": format_cents(applied),
        "left_cents": held - applied,
        "left": format_cents(held - applied),
    }


def _unapplied_for_customer(conn: Any, customer_id: int) -> list[tuple[int, int]]:
    """Each live receipt of the customer with the credit it still holds, oldest first."""
    rows = conn.execute(
        """
        SELECT p.id, p.amount_cents
             - COALESCE((SELECT SUM(a.amount_cents) FROM payment_allocations a
                         WHERE a.payment_id = p.id), 0) AS remaining_cents
        FROM payments p
        WHERE p.customer_id = :customer
          AND NOT EXISTS (SELECT 1 FROM payment_reversals r WHERE r.payment_id = p.id)
        ORDER BY p.received_on, p.id
        """,
        {"customer": customer_id},
    ).fetchall()
    return [
        (int(row["id"]), int(row["remaining_cents"]))
        for row in rows
        if int(row["remaining_cents"]) > 0
    ]


def settle_every_account(db: Database, *, actor: str, dry_run: bool = False) -> dict[str, Any]:
    """Run the sweep for every active customer, which is the end-of-day job.

    One customer at a time is fine for a phone call; the end of the day needs the
    whole book, and the answer has to add up so the cashier can tie it to the bank
    statement.
    """
    from demurly.store import organisation

    conn = db.connection
    rows: list[dict[str, Any]] = []
    for customer in organisation.list_customers(conn, active_only=True):
        outcome = settle_account(
            db, actor=actor, customer_code=str(customer["code"]), dry_run=dry_run
        )
        if not outcome["allocations"]:
            continue
        rows.append(
            {
                "customer": outcome["customer"],
                "allocations": len(outcome["allocations"]),
                "applied_cents": outcome["applied_cents"],
                "applied": outcome["applied"],
                "left": outcome["left"],
            }
        )
    applied = sum(int(row["applied_cents"]) for row in rows)
    return {
        "dry_run": dry_run,
        "customers": rows,
        "applied_cents": applied,
        "applied": format_cents(applied),
    }
