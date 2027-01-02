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

# The reason a printed credit carries, which is how a later change finds it again.
FREE_TIME = "free time "
STAYS = "Its charge stays as it is."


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
            if clock["voidable"]:
                clock["steps"] = _bill_again(conn, invoice=invoice, changed=changed)
                continue
            booking = periods.get_period(conn, changed[0])["booking_code"]
            clock["steps"], clock["note"] = _credit_the_difference(
                conn, invoice=invoice, changed=changed, terms=f"{FREE_TIME}{booking} {kind.value}"
            )
    return clocks


def _reprice(period_id: int) -> str:
    return f"clock reprice --id {period_id} --actor CLERK"


def _unapply(payment: int, number: str) -> str:
    return f"payment unapply --id {payment} --invoice {number} --reason REASON --actor CLERK"


def _credit_the_difference(
    conn: sqlite3.Connection, *, invoice: dict[str, Any], changed: list[int], terms: str
) -> tuple[list[str], str]:
    """The steps, and what to say, for a bill that a corrected move already changed.

    Such a bill cannot be voided, so what the new free time takes off is credited. The
    clock keeps its charge meanwhile, so credits given before for the same free time
    have to count. The reason in the printed command identifies them. What any other
    credit was for is not known, and a wrong amount is worse than none, so then the
    steps are left out and the credit is named.
    """
    invoice_id = int(invoice["id"])
    notes = [row for row in standing_adjustments(conn, invoice_id) if row["kind"] == "credit"]
    given = [row for row in notes if row["reason"] == terms]
    wanted = _with_tax(
        conn,
        str(invoice["customer_code"]),
        sum(_charged_too_much(conn, clock) for clock in changed),
    )
    already = _sum(given)
    take_back = wanted < already
    unknown = any(not str(row["reason"]).startswith(FREE_TIME) for row in notes)
    if unknown or (take_back and notes[: len(given)] != given):
        told = f"{format_cents(_sum(notes))} has been credited on it so far."
        return [], f"{told} Work out what the new free time still changes by hand."
    if wanted == already:
        return [], "What was credited on it already fits." if already else STAYS
    steps = _credit_steps(
        conn,
        invoice=invoice,
        amount=max(0, wanted) - (0 if take_back else already),
        taken_back=given if take_back else [],
        terms=terms,
    )
    return steps, "" if steps and wanted >= 0 else STAYS


def _sum(rows: list[dict[str, Any]]) -> int:
    return sum(int(row["amount_cents"]) for row in rows)


def _credit_steps(
    conn: sqlite3.Connection,
    *,
    invoice: dict[str, Any],
    amount: int,
    taken_back: list[dict[str, Any]],
    terms: str,
) -> list[str]:
    """Take old credits back, free what the new one needs, give it, and pay the bill again.

    Nothing comes back when the bill is smaller than the credit.
    """
    number, invoice_id = str(invoice["number"]), int(invoice["id"])
    today = utc_now()[:10]
    still_open = (
        int(invoice["total_cents"])
        + _sum(taken_back)
        - invoice_balances.paid_cents(conn, invoice_id)
        - receipts.credited_cents(conn, invoice_id)
        - receipts.written_off_cents(conn, invoice_id)
    )
    steps = [
        f"invoice reverse-credit --number {number} --reversed-on {today} "
        "--reason REASON --actor REVIEWER"
        for _ in taken_back
    ]
    money = {}
    for payment in receipts.paying_receipts(conn, invoice_id):
        if still_open < amount:
            steps.append(_unapply(payment, number))
            applied = _applied(conn, payment, number)
            still_open += applied
            money[payment] = applied + receipts.unallocated_for_payment(conn, payment)
        elif taken_back:
            money[payment] = receipts.unallocated_for_payment(conn, payment)
    if still_open < amount:
        return []
    if amount:
        steps.append(
            f"invoice credit --number {number} --issued {today} --amount {format_cents(amount)} "
            f'--reason "{terms}" --actor CLERK'
        )
    return steps + _money_back(money, total=still_open - amount, onto=number)


def _charged_too_much(conn: sqlite3.Connection, period_id: int) -> int:
    charged = int(periods.get_period(conn, period_id)["amount_cents"])
    return charged - waivers.forgiven_cents(conn, period_id) - _charge_now(conn, period_id)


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
        money = {
            payment: receipts.unallocated_for_payment(conn, payment)
            + _applied(conn, payment, number)
            for payment in paid_by
        }
        steps += _money_back(money, total=total, onto="NEW_INVOICE")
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


def _money_back(money: dict[int, int], *, total: int, onto: str) -> list[str]:
    """Put receipts on a bill until it is paid; the rest stays as credit."""
    steps = []
    for payment, available in money.items():
        if total > 0 and available > 0:
            steps.append(f"payment apply --id {payment} --invoice {onto} --actor CLERK")
            total -= available
    return steps


def _applied(conn: sqlite3.Connection, payment: int, number: str) -> int:
    return sum(
        int(row["amount_cents"])
        for row in receipts.allocations_for_payment(conn, payment)
        if row["invoice_number"] == number
    )
