"""Cheques: the paper a customer hands over, and what became of it.

A post-dated cheque is neither money nor a promise to pay on a date somebody
chose: it is an instrument with a number, a bank and a day it can be presented.
The register answers the question a controller asks every morning, which is which
cheques are due this week and which ones came back.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.cheque_views import (
    due_by_month,
    held_by_bank,
    held_by_customer,
    maturity_bands,
)
from demurly.domain.dates import days_between, event_date, format_date, parse_date
from demurly.domain.identifiers import require_text
from demurly.domain.money import format_cents, parse_cents
from demurly.domain.payments import record_payment
from demurly.specs.enums import PaymentMethod
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, receipts
from demurly.store import cheques as cheques_store
from demurly.store import customers as customer_store
from demurly.store.db import Database

STATUSES = ("held", "cleared", "bounced", "cancelled")


def register_cheque(
    db: Database,
    *,
    actor: str,
    customer_code: str,
    received_on: str,
    due_on: str,
    amount: str,
    reference: str,
    bank: str = "",
    note: str = "",
) -> dict[str, Any]:
    """Write a cheque into the register while it is still in the drawer.

    The number is unique per customer: the same reference twice is a keying
    mistake, and a register that accepts it makes the drawer impossible to count.
    """
    taker = require_text(actor, field="actor")
    cents = parse_cents(amount, field="amount")
    if cents <= 0:
        raise DemurlyError(ErrorCode.INVALID_VALUE, "a cheque must be positive", field="amount")
    received = event_date(received_on, field="received_on")
    due = parse_date(due_on, field="due_on")
    if days_between(received, due) < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            "a cheque cannot fall due before it was received",
            field="due_on",
        )
    number = require_text(reference, field="reference", limit=64)
    with db.transaction() as conn:
        customer = customer_store.get_customer(conn, customer_code)
        customer_id = int(customer["id"])
        if cheques_store.find_by_reference(conn, customer_id=customer_id, reference=number):
            raise DemurlyError(
                ErrorCode.DUPLICATE,
                f"{customer['code']} already gave us a cheque numbered {number}",
                field="reference",
            )
        cheque_id = cheques_store.insert_cheque(
            conn,
            customer_id=customer_id,
            received_on=format_date(received),
            due_on=format_date(due),
            amount_cents=cents,
            reference=number,
            bank=require_text(bank, field="bank", limit=64) if bank else "",
            note=require_text(note, field="note", limit=500) if note else "",
            recorded_by=taker,
        )
        audit.record(
            conn,
            actor=taker,
            action="cheque.recorded",
            entity="customer",
            entity_id=customer_id,
            detail={"cheque": cheque_id, "amount_cents": cents, "due_on": format_date(due)},
        )
        return cheque_view(conn, cheque_id, as_of=format_date(received))


def clear_cheque(
    db: Database,
    *,
    actor: str,
    cheque_id: int,
    cleared_on: str,
    invoice_number: str | None = None,
    amount: str | None = None,
) -> dict[str, Any]:
    """A cheque that cleared is money: it goes into the ledger as a payment.

    Recording the payment and stamping the cheque in one transaction is the point
    of the register. Two steps would let a cheque read as cleared while the money
    never reached the ledger.

    A cheque can clear for less than its face value: the bank takes its commission
    and the customer's account covers the rest. ``amount`` records what actually
    arrived and the cheque keeps a note of the shortfall, because a register that
    says the full sum arrived is a register that loses the difference.
    """
    taker = require_text(actor, field="actor")
    day = format_date(event_date(cleared_on, field="cleared_on"))
    with db.transaction() as conn:
        cheque = cheques_store.get_cheque(conn, cheque_id)
        _require_held(cheque)
        face = int(cheque["amount_cents"])
        arrived = face if amount is None else parse_cents(amount, field="amount")
        if arrived <= 0 or arrived > face:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"a cheque for {format_cents(face)} cannot clear for {format_cents(arrived)}",
                field="amount",
            )
        payment = record_payment(
            db,
            actor=taker,
            customer_code=str(cheque["customer_code"]),
            received_on=day,
            amount=format_cents(arrived),
            method=PaymentMethod.CHEQUE,
            reference=str(cheque["reference"]),
            invoice_number=invoice_number,
        )
        shortfall = face - arrived
        cheques_store.settle(
            conn,
            cheque_id=cheque_id,
            status="cleared",
            settled_on=day,
            note="" if shortfall == 0 else f"cleared short by {format_cents(shortfall)}",
        )
        audit.record(
            conn,
            actor=taker,
            action="cheque.cleared",
            entity="customer",
            entity_id=int(cheque["customer_id"]),
            detail={
                "cheque": cheque_id,
                "payment": int(payment["payment"]["id"]),
                "shortfall_cents": shortfall,
            },
        )
        view = cheque_view(conn, cheque_id, as_of=day)
        view["payment_id"] = int(payment["payment"]["id"])
        return view


def bounce_cheque(
    db: Database, *, actor: str, cheque_id: int, bounced_on: str, reason: str
) -> dict[str, Any]:
    """A cheque that came back leaves the drawer and takes the credit with it."""
    taker = require_text(actor, field="actor")
    day = format_date(event_date(bounced_on, field="bounced_on"))
    with db.transaction() as conn:
        cheque = cheques_store.get_cheque(conn, cheque_id)
        if cheque["status"] == "cleared":
            _refuse_cleared(conn, cheque, day=day)
        _require_held(cheque)
        cheques_store.settle(
            conn,
            cheque_id=cheque_id,
            status="bounced",
            settled_on=day,
            note=require_text(reason, field="reason", limit=500),
        )
        audit.record(
            conn,
            actor=taker,
            action="cheque.bounced",
            entity="customer",
            entity_id=int(cheque["customer_id"]),
            detail={"cheque": cheque_id, "reason": reason, "on": day, "due_on": cheque["due_on"]},
        )
        return cheque_view(conn, cheque_id, as_of=day)


def redeposit_cheque(
    db: Database,
    *,
    actor: str,
    cheque_id: int,
    due_on: str,
    reason: str = "",
    redeposited_on: str | None = None,
) -> dict[str, Any]:
    """Present a cheque that came back a second time, on a day the customer chose.

    Replacing it with new paper is a different act: it needs a new reference and a
    new bank slip. Presenting the same cheque again happens when the customer
    covered the account and asks the desk to try once more, and the register has
    to keep the return it already recorded.
    """
    taker = require_text(actor, field="actor")
    day = format_date(parse_date(due_on, field="due_on"))
    today = (
        format_date(event_date(redeposited_on, field="redeposited_on")) if redeposited_on else None
    )
    with db.transaction() as conn:
        cheque = cheques_store.get_cheque(conn, cheque_id)
        if cheque["status"] != "bounced":
            raise DemurlyError(
                ErrorCode.TRANSITION_BLOCKED,
                f"cheque {cheque['reference']} is {cheque['status']}; only a returned cheque can "
                "be presented again",
                field="cheque",
            )
        if (
            days_between(
                parse_date(str(cheque["settled_on"]), field="settled_on"),
                parse_date(day, field="due_on"),
            )
            < 0
        ):
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                "a cheque cannot be presented again before it came back",
                field="due_on",
            )
        if today and today < cheque["settled_on"]:
            raise DemurlyError(
                ErrorCode.INVALID_DATE,
                f"Use cheque redeposit --on {cheque['settled_on']} or later.",
                field="on",
            )
        from demurly.store.db import utc_now

        presentation = today or utc_now()[:10]
        note = f"presented again on {presentation}"
        if reason:
            note += f": {require_text(reason, field='reason', limit=500)}"
        conn.execute(
            "INSERT INTO cheque_history SELECT *,? FROM cheques WHERE id=?",
            (presentation, cheque_id),
        )
        cheques_store.redeposit(conn, cheque_id=cheque_id, due_on=day, note=note)
        audit.record(
            conn,
            actor=taker,
            action="cheque.redeposited",
            entity="customer",
            entity_id=int(cheque["customer_id"]),
            detail={"cheque": cheque_id, "due_on": day, "redeposited_on": presentation},
        )
        return cheque_view(conn, cheque_id, as_of=presentation)


def cancel_cheque(
    db: Database, *, actor: str, cheque_id: int, cancelled_on: str, reason: str
) -> dict[str, Any]:
    """A cheque handed back to the customer, or one that never existed."""
    taker = require_text(actor, field="actor")
    day = format_date(event_date(cancelled_on, field="cancelled_on"))
    with db.transaction() as conn:
        cheque = cheques_store.get_cheque(conn, cheque_id)
        _require_held(cheque)
        cheques_store.settle(
            conn,
            cheque_id=cheque_id,
            status="cancelled",
            settled_on=day,
            note=require_text(reason, field="reason", limit=500),
        )
        audit.record(
            conn,
            actor=taker,
            action="cheque.cancelled",
            entity="customer",
            entity_id=int(cheque["customer_id"]),
            detail={"cheque": cheque_id, "reason": reason, "on": day, "due_on": cheque["due_on"]},
        )
        return cheque_view(conn, cheque_id, as_of=day)


def replace_cheque(
    db: Database,
    *,
    actor: str,
    cheque_id: int,
    received_on: str,
    due_on: str,
    amount: str | None = None,
    reference: str,
    bank: str = "",
    note: str = "",
) -> dict[str, Any]:
    """Record the paper a customer gave in place of one that came back.

    The old cheque stays in the register pointing at the new one: a drawer that
    simply forgot the bounced cheque loses the reason the customer is a week late,
    and a customer whose replacement bounced too is a different conversation. The
    amount defaults to the old cheque's, because a replacement is the same debt.
    """
    with db.transaction() as conn:
        old = cheques_store.get_cheque(conn, cheque_id)
        if old["status"] not in ("held", "bounced"):
            raise DemurlyError(
                ErrorCode.TRANSITION_BLOCKED,
                f"cheque {old['reference']} is {old['status']}; there is nothing to replace",
                field="cheque",
            )
        replacement = register_cheque(
            db,
            actor=actor,
            customer_code=str(old["customer_code"]),
            received_on=received_on,
            due_on=due_on,
            amount=amount or format_cents(int(old["amount_cents"])),
            reference=reference,
            bank=bank,
            note=note,
        )
        cheques_store.mark_replaced(conn, cheque_id=cheque_id, replaced_by=int(replacement["id"]))
        if old["status"] == "held":
            cheques_store.settle(
                conn,
                cheque_id=cheque_id,
                status="cancelled",
                settled_on=format_date(event_date(received_on, field="received_on")),
                note=f"replaced by {reference}",
            )
        audit.record(
            conn,
            actor=require_text(actor, field="actor"),
            action="cheque.replaced",
            entity="customer",
            entity_id=int(old["customer_id"]),
            detail={"cheque": cheque_id, "replacement": int(replacement["id"])},
        )
        return replacement


def cheque_view(conn: Any, cheque_id: int, *, as_of: str) -> dict[str, Any]:
    """One cheque, with how many days it has left or how many it is late."""
    cheque = cheques_store.get_cheque(conn, cheque_id)
    return _row(cheque, parse_date(as_of, field="as_of"))


def cheque_register(
    db: Database,
    *,
    as_of: str,
    customer_code: str | None = None,
    status: str | None = None,
    due_within: int | None = None,
) -> dict[str, Any]:
    """The drawer as it stands: what is held, what is due, what came back.

    Held cheques are counted by how close their day is, because a cheque nobody
    presents on its date is a cheque that quietly becomes a phone call. The totals
    follow the filter: a drawer narrowed to the week totals the week.
    """
    day = parse_date(as_of, field="as_of")
    if status is not None and status not in STATUSES:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"status must be one of {', '.join(STATUSES)}; got {status}",
            field="status",
        )
    with db.transaction() as conn:
        customer_id = None
        if customer_code is not None:
            customer_id = int(customer_store.get_customer(conn, customer_code)["id"])
        rows = cheques_store.list_cheques(conn, status=status, customer_id=customer_id)
    entries = [_row(row, day) for row in rows]
    if due_within is not None:
        entries = [
            entry
            for entry in entries
            if entry["held"] and entry["days_left"] is not None and entry["days_left"] <= due_within
        ]
    held = [entry for entry in entries if entry["held"]]
    return {
        "as_of": format_date(day),
        "customer": None if customer_code is None else customer_code.upper(),
        "status": status,
        "cheques": entries,
        "count": len(entries),
        "held_count": len(held),
        "held": format_cents(sum(entry["amount_cents"] for entry in held)),
        "held_cents": sum(entry["amount_cents"] for entry in held),
        "overdue": format_cents(sum(entry["amount_cents"] for entry in held if entry["overdue"])),
        "overdue_count": sum(1 for entry in held if entry["overdue"]),
        "due_soon": format_cents(
            sum(entry["amount_cents"] for entry in held if 0 <= (entry["days_left"] or 0) <= 7)
        ),
        "bounced": format_cents(
            sum(entry["amount_cents"] for entry in entries if entry["status"] == "bounced")
        ),
        "by_bank": held_by_bank(held),
        "maturity": maturity_bands(held),
        "by_customer": held_by_customer(held),
        "by_month": due_by_month(held),
    }


def _row(cheque: dict[str, Any], day: Any) -> dict[str, Any]:
    """One register line: the days are computed against the day being reported."""
    held = cheque["status"] == "held"
    left = days_between(day, parse_date(cheque["due_on"], field="due_on")) if held else None
    return {
        "id": int(cheque["id"]),
        "customer": cheque["customer_code"],
        "customer_name": cheque["customer_name"],
        "reference": cheque["reference"],
        "bank": cheque["bank"],
        "received_on": cheque["received_on"],
        "due_on": cheque["due_on"],
        "amount": format_cents(int(cheque["amount_cents"])),
        "amount_cents": int(cheque["amount_cents"]),
        "status": cheque["status"],
        "settled_on": cheque["settled_on"],
        "replaced_by": cheque.get("replaced_by"),
        "note": cheque["note"],
        "held": held,
        "days_left": left,
        "overdue": held and left is not None and left < 0,
    }


def _refuse_cleared(conn: Any, cheque: dict[str, Any], *, day: str) -> None:
    """Send the clerk to the receipt: a cleared cheque is money, and the money goes back."""
    receipt = receipts.payment_with_reference(
        conn, customer_id=int(cheque["customer_id"]), reference=str(cheque["reference"])
    )
    if receipt is None:
        return
    raise DemurlyError(
        ErrorCode.TRANSITION_BLOCKED,
        f"cheque {cheque['reference']} cleared on {cheque['settled_on']} and counts as money. "
        f"Use payment reverse --id {receipt['id']} --reversed-on {day} --reason REASON "
        "--actor CLERK, which also marks the cheque as returned.",
        field="cheque",
        hint="the bills it paid go back in the open",
    )


def _require_held(cheque: dict[str, Any]) -> None:
    """Only a cheque still in the drawer can become anything else."""
    if cheque["status"] != "held":
        raise DemurlyError(
            ErrorCode.TRANSITION_BLOCKED,
            f"cheque {cheque['reference']} is already {cheque['status']}",
            field="cheque",
        )


__all__ = [
    "STATUSES",
    "bounce_cheque",
    "cancel_cheque",
    "cheque_register",
    "cheque_view",
    "clear_cheque",
    "register_cheque",
    "replace_cheque",
]
