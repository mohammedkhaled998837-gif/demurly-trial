"""Pricing an invoice: which periods, what discount, what VAT.

The arithmetic of an invoice lives here so the issuing path reads as a sequence
of decisions - price, check the claim window, check the credit limit, write -
rather than as a page of sums.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.money import apply_basis_points, format_cents
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import invoice_balances, receipts, reports


def _price_everything(
    conn: Any,
    customer: dict[str, Any],
    *,
    period_ids: tuple[int, ...] = (),
    through: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, int, int, int]:
    """Price the unbilled periods of a customer and refuse when there is nothing to bill."""
    periods = reports.billable_periods_for_customer(conn, int(customer["id"]))
    if through:
        periods = [p for p in periods if p["end_on"] <= through]
    if period_ids:
        wanted = set(period_ids)
        periods = [period for period in periods if int(period["id"]) in wanted]
        missing = wanted - {int(period["id"]) for period in periods}
        if missing:
            raise DemurlyError(
                ErrorCode.NOT_FOUND,
                "period(s) "
                + ", ".join(str(item) for item in sorted(missing))
                + " are not closed and unbilled for this customer",
                field="periods",
            )
    if not periods:
        raise DemurlyError(
            ErrorCode.NOTHING_TO_INVOICE,
            f"{customer['code']} has no closed period waiting for an invoice",
            field="customer",
        )
    priced = [_price_line(period) for period in periods]
    billable = [line for line in priced if line["amount_cents"] > 0]
    if not billable:
        raise DemurlyError(
            ErrorCode.NOTHING_TO_INVOICE,
            f"every unbilled period of {customer['code']} was waived in full",
            field="customer",
        )
    subtotal = sum(line["amount_cents"] for line in billable)
    discount = apply_basis_points(subtotal, int(customer["discount_bp"]))
    net = subtotal - discount
    vat = apply_basis_points(net, int(customer["vat_bp"]))
    return priced, billable, subtotal, discount, vat, net + vat


def _price_line(period: dict[str, Any]) -> dict[str, Any]:
    waiver = int(period["waiver_cents"])
    amount = max(0, int(period["amount_cents"]) - waiver)
    days = int(period["billable_days"])
    unit = 0 if days == 0 else int((amount + days // 2) // days)
    description = (
        f"{period['charge_kind'].capitalize()} {period['container_number']} "
        f"({period['type_code']}) {period['start_on']} to {period['end_on']}"
    )
    if waiver:
        description += f", waiver {format_cents(waiver)}"
    return {
        "period_id": int(period["id"]),
        "description": description,
        "quantity_days": days,
        "unit_cents": unit,
        "amount_cents": amount,
    }


def _require_credit(customer: dict[str, Any], total: int, conn: Any) -> None:
    limit = int(customer["credit_limit_cents"])
    if limit <= 0:
        return
    outstanding = invoice_balances.outstanding_cents(conn, int(customer["id"]))
    held = receipts.credit_balance_cents(conn, int(customer["id"]))
    exposed = outstanding - held
    if exposed + total > limit:
        raise DemurlyError(
            ErrorCode.CREDIT_LIMIT_EXCEEDED,
            f"{customer['code']} owes {format_cents(outstanding)} with "
            f"{format_cents(held)} on account against a limit of {format_cents(limit)}; "
            f"this invoice of {format_cents(total)} would exceed it",
            field="customer",
        )
