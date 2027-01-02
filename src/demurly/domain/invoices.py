"""Invoicing and settlement: from closed periods to money in the bank.

An invoice is built from every closed period of one customer that no invoice has
claimed yet, minus any waiver a dispute granted. The customer's discount applies
to the subtotal, the payment terms set the due date, and a credit limit - when
the customer has one - refuses an invoice that would push them past it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from demurly.domain.dates import add_days, format_date, parse_date
from demurly.domain.identifiers import require_text
from demurly.domain.invoice_pricing import _price_everything, _require_credit
from demurly.domain.invoice_reads import (
    _time_barred,
    invoice_view,
    next_invoice_number,
    preview_invoice,
)
from demurly.domain.money import format_cents
from demurly.specs.enums import InvoiceStatus, PeriodStatus
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, billing, invoice_balances, organisation, periods, receipts
from demurly.store.db import Database, utc_now


@dataclass(frozen=True)
class InvoiceOutcome:
    """The stored invoice with its lines and totals."""

    invoice: dict[str, Any]
    lines: list[dict[str, Any]]
    asked_on: str

    def as_dict(self) -> dict[str, Any]:
        """Flat machine-readable form."""
        return {
            "number": self.invoice["number"],
            "customer": self.invoice["customer_code"],
            "issued_on": self.invoice["issued_on"],
            "asked_on": self.asked_on,
            "due_on": self.invoice["due_on"],
            "subtotal": format_cents(int(self.invoice["subtotal_cents"])),
            "discount": format_cents(int(self.invoice["discount_cents"])),
            "vat": format_cents(int(self.invoice["vat_cents"])),
            "total": format_cents(int(self.invoice["total_cents"])),
            "lines": len(self.lines),
        }


def _hold_or_allowed(
    conn: Any, customer: dict[str, Any], *, actor: str, allow: bool, reason: str, as_of: str | None
) -> None:
    """A customer stopped by hand takes no new invoice, unless the desk says why.

    The credit limit is arithmetic and refuses on its own; a hold is a decision
    somebody made and can be overruled, but only out loud, so the audit log carries
    the reason a stopped account was billed anyway.
    """
    from demurly.store import credit_holds as holds_store

    standing = holds_store.open_hold(conn, int(customer["id"]), as_of=as_of)
    if standing is None:
        return
    if not allow:
        raise DemurlyError(
            ErrorCode.INVOICE_STATE,
            f"{customer['code']} is on credit hold since {standing['placed_on']}: "
            f"{standing['reason']}. For an authorised exception use invoice create "
            "--allow-held --hold-reason REASON. For a gate date use move list then move correct.",
            field="customer",
        )
    why = reason.strip()
    if not why:
        raise DemurlyError(
            ErrorCode.MISSING_FIELD,
            f"{customer['code']} is on credit hold; say why it is billed anyway",
            field="hold_reason",
        )
    audit.record(
        conn,
        actor=actor,
        action="invoice.hold_overridden",
        entity="customer",
        entity_id=int(customer["id"]),
        detail={"hold_id": int(standing["id"]), "reason": why},
    )


def create_invoice(
    db: Database,
    *,
    actor: str,
    customer_code: str,
    issued_on: str,
    number: str | None = None,
    period_ids: tuple[int, ...] = (),
    accept_time_barred: bool = False,
    time_bar_reason: str = "",
    allow_held: bool = False,
    hold_reason: str = "",
    billing_run: bool = False,
) -> InvoiceOutcome:
    """Bill the closed periods of a customer, all of them or a chosen set.

    A customer whose contract carries a claim window has to be billed inside it:
    a carrier that raises demurrage after the window has agreed to lose the claim,
    and the desk should not find that out in an audit. ``accept_time_barred``
    raises the invoice anyway and records why, because a desk sometimes decides a
    relationship is worth the exposure.
    """
    with db.transaction() as conn:
        customer = organisation.get_customer(conn, customer_code)
        day = format_date(parse_date(issued_on, field="issued_on"))
        priced, billable, subtotal, discount, vat, total = _price_everything(
            conn, customer, period_ids=period_ids, through=day if billing_run else None
        )
        asked = day
        day = _replacement_day(conn, billable, day)
        barred = _barred_or_accepted(
            conn, customer, billable, day, accept=accept_time_barred, reason=time_bar_reason
        )
        _hold_or_allowed(
            conn,
            customer,
            actor=actor,
            allow=allow_held,
            reason=hold_reason,
            as_of=day if billing_run else None,
        )
        _require_credit(customer, total, conn)
        invoice_number = number or next_invoice_number(conn, day)
        due_on = format_date(
            add_days(parse_date(day, field="issued_on"), int(customer["payment_terms_days"]))
        )
        invoice_id = _write_invoice(
            conn,
            customer=customer,
            number=invoice_number,
            day=day,
            due_on=due_on,
            subtotal=subtotal,
            discount=discount,
            vat=vat,
            total=total,
        )
        _write_lines(conn, invoice_id=invoice_id, billable=billable, priced=priced)
        audit.record(
            conn,
            actor=actor,
            action="invoice.created",
            entity="invoice",
            entity_id=invoice_id,
            detail=_audit_detail(
                number=invoice_number,
                customer=customer,
                total=total,
                vat=vat,
                billable=billable,
                barred=barred,
                reason=time_bar_reason,
            ),
        )
        return InvoiceOutcome(
            invoice=billing.get_invoice(conn, invoice_number),
            lines=billing.lines_for_invoice(conn, invoice_id),
            asked_on=asked,
        )


def _replacement_day(conn: Any, billable: list[dict[str, Any]], day: str) -> str:
    """The day a bill may carry when it replaces a voided one.

    Only the same billed clock identifies a replacement, because other work can
    share its date, amount or customer. A replacement dated before the void would
    bill the clock twice in between, so it takes today.
    """
    for line in billable:
        voided = conn.execute(
            """SELECT max(v.voided_on) FROM archived_lines l
            JOIN invoices v ON v.id=l.invoice_id
            JOIN charge_periods old ON old.id=l.period_id
            JOIN charge_periods p ON p.id=? AND old.container_id=p.container_id
                AND old.booking_id=p.booking_id AND old.charge_kind=p.charge_kind""",
            (line["period_id"],),
        ).fetchone()[0]
        if voided and day < voided:
            return utc_now()[:10]
    return day


def _barred_or_accepted(
    conn: Any,
    customer: dict[str, Any],
    billable: list[dict[str, Any]],
    day: str,
    *,
    accept: bool,
    reason: str,
) -> list[dict[str, Any]]:
    """The periods outside the claim window, refused unless the desk says why not."""
    barred = _time_barred(conn, customer, billable, day)
    if barred and not accept:
        worst = barred[0]
        raise DemurlyError(
            ErrorCode.TIME_BARRED,
            f"period #{worst['period_id']} closed {worst['days_since_close']} days before "
            f"{day}, past the {worst['claim_window_days']}-day claim window of "
            f"{customer['code']}",
            field="customer",
        )
    if barred:
        require_text(reason, field="time_bar_reason", limit=500)
    return barred


def _write_invoice(
    conn: Any,
    *,
    customer: dict[str, Any],
    number: str,
    day: str,
    due_on: str,
    subtotal: int,
    discount: int,
    vat: int,
    total: int,
) -> int:
    """Store the invoice header and answer its id."""
    return billing.create_invoice(
        conn,
        number=number,
        customer_id=int(customer["id"]),
        issued_on=day,
        due_on=due_on,
        subtotal_cents=subtotal,
        discount_cents=discount,
        vat_cents=vat,
        total_cents=total,
    )


def _write_lines(
    conn: Any,
    *,
    invoice_id: int,
    billable: list[dict[str, Any]],
    priced: list[dict[str, Any]],
) -> None:
    """Store one line per billed period, and mark what came out at nothing."""
    for line in billable:
        billing.insert_line(
            conn,
            invoice_id=invoice_id,
            period_id=int(line["period_id"]),
            description=line["description"],
            quantity_days=int(line["quantity_days"]),
            unit_cents=int(line["unit_cents"]),
            amount_cents=int(line["amount_cents"]),
        )
        periods.set_period_status(conn, int(line["period_id"]), PeriodStatus.INVOICED)
    for line in priced:
        if line["amount_cents"] <= 0:
            periods.set_period_status(conn, int(line["period_id"]), PeriodStatus.WAIVED)


def _audit_detail(
    *,
    number: str,
    customer: dict[str, Any],
    total: int,
    vat: int,
    billable: list[dict[str, Any]],
    barred: list[dict[str, Any]],
    reason: str,
) -> dict[str, Any]:
    """What the audit trail records about the invoice that was raised."""
    detail: dict[str, Any] = {
        "number": number,
        "customer": customer["code"],
        "total_cents": total,
        "vat_cents": vat,
        "periods": len(billable),
    }
    if barred:
        detail["time_barred"] = {
            "periods": [item["period_id"] for item in barred],
            "reason": reason,
        }
    return detail


def void_invoice(db: Database, *, actor: str, number: str, reason: str) -> dict[str, Any]:
    """Void an unpaid invoice, returning its periods to closed and dropping its lines.

    The invoice row stays, with its totals and the audit entry, so the fact that
    an invoice existed and was voided is never lost. Its lines are deleted
    because a void invoice must not keep claiming the periods it billed.
    """
    with db.transaction() as conn:
        invoice = billing.get_invoice(conn, number)
        if invoice["status"] == InvoiceStatus.VOID.value:
            raise DemurlyError(
                ErrorCode.INVOICE_STATE,
                f"invoice {invoice['number']} is already void",
                field="number",
            )
        if (
            invoice["corrects"]
            or conn.execute(
                "SELECT 1 FROM bill_changes WHERE invoice_id=? AND subtotal_change!=0",
                (invoice["id"],),
            ).fetchone()
        ):
            raise DemurlyError(
                ErrorCode.INVOICE_STATE,
                "Linked corrections exist. Use move list then move correct --id ID "
                "--on DAY --actor CLERK --reason REASON.",
            )
        paid = invoice_balances.paid_cents(conn, int(invoice["id"]))
        credited = receipts.credited_cents(conn, int(invoice["id"]))
        written = receipts.written_off_cents(conn, int(invoice["id"]))
        attached = [
            name
            for name, amount in (
                ("payments", paid),
                ("a credit note", credited),
                ("a write-off", written),
            )
            if amount > 0
        ]
        if attached:
            from demurly.domain.corrections import adjustment_steps
            from demurly.store.db import utc_now

            actions = adjustment_steps(conn, invoice["id"], invoice["number"], utc_now()[:10])
            for row in conn.execute(
                """SELECT DISTINCT payment_id FROM payment_allocations
                WHERE invoice_id=? AND payment_id NOT IN
                (SELECT payment_id FROM payment_reversals)""",
                (invoice["id"],),
            ):
                actions += (
                    f" payment unapply --id {row[0]} --invoice {invoice['number']} "
                    "--actor CLERK --reason REASON."
                )
            raise DemurlyError(
                ErrorCode.INVOICE_STATE,
                f"invoice {invoice['number']} carries {' and '.join(attached)}; "
                f"reverse them before voiding it. {actions} "
                "For a date error use move list then move correct.",
                field="number",
            )
        justification = require_text(reason, field="reason", limit=500)
        for line in billing.lines_for_invoice(conn, int(invoice["id"])):
            if line["period_id"] is not None:
                periods.set_period_status(conn, int(line["period_id"]), PeriodStatus.CLOSED)
        from demurly.store.db import now

        conn.execute(
            "UPDATE invoices SET voided_on=? WHERE id=?", (now().date().isoformat(), invoice["id"])
        )
        billing.delete_lines(conn, int(invoice["id"]))
        billing.set_invoice_status(conn, int(invoice["id"]), InvoiceStatus.VOID)
        audit.record(
            conn,
            actor=actor,
            action="invoice.voided",
            entity="invoice",
            entity_id=int(invoice["id"]),
            detail={"number": invoice["number"], "reason": justification},
        )
        return billing.get_invoice(conn, invoice["number"])


__all__ = [
    "InvoiceOutcome",
    "create_invoice",
    "invoice_view",
    "next_invoice_number",
    "preview_invoice",
    "void_invoice",
]
