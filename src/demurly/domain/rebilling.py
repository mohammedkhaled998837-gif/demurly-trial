"""The commands that put a bill right after the free time under it changed.

A void leaves each clock at the price it had, so billing again without a new price
in between raises the same invoice. The steps are worked out from the ledger, in
the order they run, so the desk can type them as they stand.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.domain.clock import price_clock
from demurly.domain.corrections import standing_adjustments
from demurly.domain.money import apply_basis_points, format_cents
from demurly.specs.enums import ChargeKind
from demurly.store import (
    billing,
    equipment,
    invoice_balances,
    organisation,
    periods,
    receipts,
    waivers,
)
from demurly.store.db import utc_now


def clocks_to_put_right(
    conn: sqlite3.Connection, *, booking_id: int, kind: ChargeKind
) -> list[dict[str, Any]]:
    """Clocks that keep the charge of the old free time, each with the steps to run.

    One invoice can bill several of them. Its steps stand on the first, because the
    invoice is voided and raised once.
    """
    clocks = periods.already_priced(conn, booking_id=booking_id, charge_kind=kind.value)
    told: set[str] = set()
    for clock in clocks:
        number = clock["invoice"]
        if number is None:
            clock["steps"] = [_reprice(int(clock["period_id"]))]
        elif number in told:
            clock["steps"] = []
        else:
            told.add(number)
            changed = [int(row["period_id"]) for row in clocks if row["invoice"] == number]
            invoice = billing.get_invoice(conn, number)
            clock["voidable"] = not billing.has_linked_corrections(conn, invoice)
            work_out = _bill_again if clock["voidable"] else _credit_the_difference
            clock["steps"] = work_out(conn, invoice=invoice, changed=changed)
    return clocks


def _reprice(period_id: int) -> str:
    return f"clock reprice --id {period_id} --actor CLERK"


def _unapply(payment: int, number: str) -> str:
    return f"payment unapply --id {payment} --invoice {number} --reason REASON --actor CLERK"


def _credit_the_difference(
    conn: sqlite3.Connection, *, invoice: dict[str, Any], changed: list[int]
) -> list[str]:
    """Credit what the new free time takes off a bill that a corrected move already changed.

    Such a bill cannot be voided. Nothing is offered when the charge goes up, or when the
    bill is smaller than the difference, because no single command would put it right.
    """
    number = str(invoice["number"])
    less = sum(
        int(periods.get_period(conn, clock)["amount_cents"])
        - waivers.forgiven_cents(conn, clock)
        - _charge_now(conn, clock)
        for clock in changed
    )
    due = _with_tax(conn, str(invoice["customer_code"]), less)
    invoice_id = int(invoice["id"])
    still_open = int(invoice["total_cents"]) - (
        invoice_balances.paid_cents(conn, invoice_id)
        + receipts.credited_cents(conn, invoice_id)
        + receipts.written_off_cents(conn, invoice_id)
    )
    steps = []
    freed = []
    for payment in receipts.paying_receipts(conn, invoice_id):
        if still_open >= due:
            break
        steps.append(_unapply(payment, number))
        freed.append(payment)
        still_open += _applied(conn, payment, number)
    if due <= 0 or still_open < due:
        return []
    steps.append(
        f"invoice credit --number {number} --issued {utc_now()[:10]} --amount {format_cents(due)} "
        "--reason REASON --actor CLERK"
    )
    return steps + _money_back(
        conn, number=number, paid_by=freed, total=still_open - due, onto=number
    )


def _bill_again(
    conn: sqlite3.Connection, *, invoice: dict[str, Any], changed: list[int]
) -> list[str]:
    """Free the invoice, void it, price the clocks again, bill, and put the money back."""
    number = str(invoice["number"])
    today = utc_now()[:10]
    paid_by = receipts.paying_receipts(conn, int(invoice["id"]))
    steps = [
        f"invoice reverse-{row['kind']} --number {number} --reversed-on {today} "
        "--reason REASON --actor REVIEWER"
        for row in standing_adjustments(conn, int(invoice["id"]))
    ]
    steps += [_unapply(payment, number) for payment in paid_by]
    steps.append(f"invoice void --number {number} --reason REASON --actor CLERK")
    steps += [_reprice(period_id) for period_id in changed]
    lines = {
        int(line["period_id"]): int(line["amount_cents"])
        for line in billing.lines_for_invoice(conn, int(invoice["id"]))
        if line["period_id"] is not None
    }
    lines.update({period_id: _charge_now(conn, period_id) for period_id in changed})
    billed = [period_id for period_id, amount in lines.items() if amount > 0]
    if billed:
        chosen = " ".join(f"--period {period_id}" for period_id in billed)
        steps.append(
            f"invoice create --customer {invoice['customer_code']} --issued {today} "
            f"{chosen} --actor CLERK"
        )
        total = _with_tax(conn, str(invoice["customer_code"]), sum(lines.values()))
        steps += _money_back(conn, number=number, paid_by=paid_by, total=total, onto="NEW_INVOICE")
    return steps


def _charge_now(conn: sqlite3.Connection, period_id: int) -> int:
    """What a clock charges on the free time in force now, less what was waived on it."""
    period = periods.get_period(conn, period_id)
    pricing = price_clock(
        conn,
        container=equipment.get_container(conn, str(period["container_number"])),
        booking=equipment.get_booking(conn, str(period["booking_code"])),
        kind=ChargeKind.parse(period["charge_kind"], field="charge_kind"),
    )
    return max(0, pricing.amount_cents - waivers.forgiven_cents(conn, period_id))


def _with_tax(conn: sqlite3.Connection, customer_code: str, subtotal: int) -> int:
    customer = organisation.get_customer(conn, customer_code)
    net = subtotal - apply_basis_points(subtotal, int(customer["discount_bp"]))
    return net + apply_basis_points(net, int(customer["vat_bp"]))


def _money_back(
    conn: sqlite3.Connection, *, number: str, paid_by: list[int], total: int, onto: str
) -> list[str]:
    """Put the receipts on a bill until it is paid; the rest stays as credit."""
    steps = []
    for payment in paid_by:
        if total <= 0:
            break
        steps.append(f"payment apply --id {payment} --invoice {onto} --actor CLERK")
        total -= receipts.unallocated_for_payment(conn, payment) + _applied(conn, payment, number)
    return steps


def _applied(conn: sqlite3.Connection, payment: int, number: str) -> int:
    return sum(
        int(row["amount_cents"])
        for row in receipts.allocations_for_payment(conn, payment)
        if row["invoice_number"] == number
    )
