"""Waiving part of a period, and voiding it outright.

Both take money off a period that has already been priced, so they sit together
and apart from the module that computes and prices one.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.clock_admin import period_view
from demurly.specs.enums import PeriodStatus
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, periods
from demurly.store.db import Database


def void_period(db: Database, *, actor: str, period_id: int, reason: str) -> dict[str, Any]:
    """Void a period that has not been invoiced or disputed, with a reason."""
    from demurly.domain.identifiers import require_text

    with db.transaction() as conn:
        period = periods.get_period(conn, period_id)
        if period["status"] == PeriodStatus.VOID.value:
            raise DemurlyError(
                ErrorCode.PERIOD_STATE,
                f"period #{period_id} is already void",
                field="period",
            )
        if period["status"] in {PeriodStatus.INVOICED.value, PeriodStatus.DISPUTED.value}:
            raise DemurlyError(
                ErrorCode.PERIOD_STATE,
                f"period #{period_id} is {period['status']}. Use clock show --period "
                f"{period_id} and dispute list or invoice list to locate the linked entry. "
                "For a date error use move list then move correct --id ID --on DAY "
                "--reason REASON --actor CLERK.",
                field="period",
            )
        justification = require_text(reason, field="reason", limit=500)
        periods.remember_period(conn, period_id)
        periods.set_period_status(conn, period_id, PeriodStatus.VOID)
        audit.record(
            conn,
            actor=actor,
            action="period.voided",
            entity="period",
            entity_id=period_id,
            detail={"container": period["container_number"], "reason": justification},
        )
        return periods.get_period(conn, period_id)


def waive_period(
    db: Database,
    *,
    actor: str,
    period_id: int,
    waived_on: str,
    amount: str,
    reason: str,
) -> dict[str, Any]:
    """Give up part of a period as goodwill, without pretending it was a dispute.

    Refused once the period is on an invoice: the customer has seen that figure,
    and a change after the fact belongs in a credit note, where it is visible.
    """
    from demurly.domain.identifiers import require_text
    from demurly.domain.money import format_cents, parse_cents
    from demurly.store import waivers

    cents = parse_cents(amount, field="amount")
    if cents <= 0:
        raise DemurlyError(ErrorCode.INVALID_VALUE, "a waiver must be positive", field="amount")
    with db.transaction() as conn:
        period = periods.get_period(conn, period_id)
        if period["status"] in {PeriodStatus.VOID.value, PeriodStatus.INVOICED.value}:
            raise DemurlyError(
                ErrorCode.PERIOD_STATE,
                f"period #{period_id} is {period['status']} and cannot be waived",
                field="period",
            )
        already = waivers.waived_cents_for_period(conn, period_id)
        remaining = int(period["amount_cents"]) - already
        if cents > remaining:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"waiver {format_cents(cents)} exceeds the {format_cents(max(0, remaining))} "
                f"left on period #{period_id}",
                field="amount",
            )
        justification = require_text(reason, field="reason", limit=500)
        waivers.insert_waiver(
            conn,
            period_id=period_id,
            waived_on=waived_on,
            amount_cents=cents,
            reason=justification,
            created_by=actor,
        )
        audit.record(
            conn,
            actor=actor,
            action="period.waived",
            entity="charge_period",
            entity_id=period_id,
            detail={"amount_cents": cents, "reason": justification},
        )
        return period_view(db, period_id)
