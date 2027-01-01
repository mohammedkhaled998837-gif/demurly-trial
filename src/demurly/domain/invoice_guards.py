"""The checks every movement of invoice money makes first.

A credit note, a write-off and an applied deposit all ask the same three
questions before they touch a figure: is the amount positive, is the invoice
still live, and is the amount inside what the invoice still owes. Spelled out per
caller they drift apart, so they live here and each caller names what it is
moving.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.money import format_cents, parse_cents
from demurly.specs.enums import InvoiceStatus
from demurly.specs.errors import DemurlyError, ErrorCode


def positive_cents(amount: str | None, *, label: str) -> int:
    """The amount in cents, refusing anything that is not positive."""
    cents = parse_cents(amount, field="amount") if amount is not None else 0
    if cents <= 0:
        raise DemurlyError(ErrorCode.INVALID_VALUE, f"{label} must be positive", field="amount")
    return cents


def require_live_invoice(invoice: dict[str, Any], *, field: str = "number") -> None:
    """Refuse an invoice that has been voided."""
    if invoice["status"] == InvoiceStatus.VOID.value:
        raise DemurlyError(
            ErrorCode.INVOICE_STATE, f"invoice {invoice['number']} is void", field=field
        )


def require_issued(invoice: dict[str, Any], day: str, *, option: str) -> None:
    """Refuse an entry dated before the bill it belongs to existed."""
    if day < invoice["issued_on"]:
        raise DemurlyError(
            ErrorCode.INVALID_DATE,
            f"{invoice['number']} was issued on {invoice['issued_on']}, so nothing against it can "
            f"be dated {day}. Use {option} {invoice['issued_on']} or later.",
        )


def require_within(remaining: int, cents: int, *, label: str, invoice: dict[str, Any]) -> None:
    """Refuse an amount larger than what the invoice still owes."""
    if cents > remaining:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"{label} {format_cents(cents)} exceeds the {format_cents(remaining)} still open "
            f"on invoice {invoice['number']}",
            field="amount",
        )
