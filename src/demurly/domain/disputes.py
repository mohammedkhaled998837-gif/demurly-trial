"""Disputes: a customer contests a charge period, a second person decides.

An open dispute freezes the period: it cannot be invoiced until it is decided.
An upheld dispute carries a waiver; a full waiver turns the period into a
waived one that never reaches an invoice. The decider must differ from the
person who opened the dispute, which is the only segregation this small tool
can honestly claim.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.dates import format_date, parse_date
from demurly.domain.identifiers import require_text
from demurly.domain.money import format_cents, parse_cents
from demurly.specs.enums import DisputeStatus, PeriodStatus
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, periods
from demurly.store import disputes as disputes_store
from demurly.store.db import Database


def open_dispute(
    db: Database,
    *,
    actor: str,
    period_id: int,
    opened_on: str,
    reason: str,
    respond_by: str | None = None,
) -> dict[str, Any]:
    """Contest a closed period and freeze it until a decision.

    A dispute that carries a response deadline is one the desk has promised to
    decide by; the report names the ones past it, so a frozen period cannot sit
    quietly behind a date nobody watches.
    """
    opened = parse_date(opened_on, field="opened_on")
    deadline = None
    if respond_by is not None:
        deadline = parse_date(respond_by, field="respond_by")
        if deadline < opened:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"the deadline {respond_by} is before the dispute was opened on {opened_on}",
                field="respond_by",
            )
    with db.transaction() as conn:
        period = periods.get_period(conn, period_id)
        if period["status"] != PeriodStatus.CLOSED.value:
            raise DemurlyError(
                ErrorCode.PERIOD_STATE,
                f"period #{period_id} is {period['status']}; only a closed period can be disputed",
                field="period",
            )
        existing = disputes_store.open_dispute_for_period(conn, period_id)
        if existing is not None:
            raise DemurlyError(
                ErrorCode.OPEN_DISPUTE,
                f"period #{period_id} already has open dispute #{existing['id']}",
                field="period",
            )
        dispute_id = disputes_store.insert_dispute(
            conn,
            period_id=period_id,
            opened_on=format_date(opened),
            opened_by=require_text(actor, field="actor"),
            reason=require_text(reason, field="reason", limit=500),
            respond_by=format_date(deadline) if deadline is not None else None,
        )
        periods.set_period_status(conn, period_id, PeriodStatus.DISPUTED)
        audit.record(
            conn,
            actor=actor,
            action="dispute.opened",
            entity="dispute",
            entity_id=dispute_id,
            detail={"period": period_id, "container": period["container_number"]},
        )
        return disputes_store.get_dispute(conn, dispute_id)


def decide_dispute(
    db: Database,
    *,
    actor: str,
    dispute_id: int,
    decision: DisputeStatus,
    decided_on: str,
    waiver: str = "0.00",
    note: str = "",
) -> dict[str, Any]:
    """Decide a dispute and move its period to the matching state."""
    if decision not in {DisputeStatus.UPHELD, DisputeStatus.REJECTED, DisputeStatus.WITHDRAWN}:
        raise DemurlyError(
            ErrorCode.DISPUTE_STATE,
            f"a decision is upheld, rejected or withdrawn; got {decision.value}",
            field="decision",
        )
    waiver_cents = parse_cents(waiver, field="waiver")
    with db.transaction() as conn:
        dispute = disputes_store.get_dispute(conn, dispute_id)
        if dispute["status"] != DisputeStatus.OPEN.value:
            raise DemurlyError(
                ErrorCode.DISPUTE_STATE,
                f"dispute #{dispute_id} is already {dispute['status']}",
                field="dispute",
            )
        decider = require_text(actor, field="actor")
        if decider == dispute["opened_by"]:
            raise DemurlyError(
                ErrorCode.DISPUTE_STATE,
                "the person who opened the dispute cannot decide it",
                field="actor",
            )
        amount = int(dispute["amount_cents"])
        if decision is DisputeStatus.UPHELD and waiver_cents > amount:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"waiver {format_cents(waiver_cents)} exceeds the charge {format_cents(amount)}",
                field="waiver",
            )
        applied_waiver = waiver_cents if decision is DisputeStatus.UPHELD else 0
        disputes_store.decide_dispute(
            conn,
            dispute_id=dispute_id,
            status=decision,
            waiver_cents=applied_waiver,
            decided_on=decided_on,
            decided_by=decider,
            note=require_text(note, field="note", limit=500) if note else "",
        )
        period_status = _period_status_after(decision, applied_waiver, amount)
        periods.set_period_status(conn, int(dispute["period_id"]), period_status)
        audit.record(
            conn,
            actor=actor,
            action=f"dispute.{decision.value}",
            entity="dispute",
            entity_id=dispute_id,
            detail={"waiver_cents": applied_waiver, "period": int(dispute["period_id"])},
        )
        return disputes_store.get_dispute(conn, dispute_id)


def extend_deadline(
    db: Database, *, actor: str, dispute_id: int, respond_by: str, note: str = ""
) -> dict[str, Any]:
    """Move a promised decision date later, because the carrier asked for time.

    A deadline that can be shortened in silence is not a deadline, so the new date
    has to be later than the one it replaces, and the move is recorded with who
    made it and why.
    """
    with db.transaction() as conn:
        dispute = disputes_store.get_dispute(conn, dispute_id)
        if dispute["status"] != DisputeStatus.OPEN.value:
            raise DemurlyError(
                ErrorCode.DISPUTE_STATE,
                f"dispute #{dispute_id} is already {dispute['status']}",
                field="dispute",
            )
        mover = require_text(actor, field="actor")
        promised = parse_date(respond_by, field="respond_by")
        opened = parse_date(dispute["opened_on"], field="opened_on")
        if promised <= opened:
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"the new deadline {format_date(promised)} is not after the dispute was opened "
                f"on {dispute['opened_on']}",
                field="respond_by",
            )
        current = dispute["respond_by"]
        if current is not None and promised <= parse_date(current, field="respond_by"):
            raise DemurlyError(
                ErrorCode.INVALID_VALUE,
                f"the deadline is already {current}; an extension has to be later than that",
                field="respond_by",
            )
        disputes_store.set_respond_by(conn, dispute_id=dispute_id, respond_by=format_date(promised))
        audit.record(
            conn,
            actor=mover,
            action="dispute.extended",
            entity="dispute",
            entity_id=dispute_id,
            detail={
                "from": current,
                "to": format_date(promised),
                "note": require_text(note, field="note", limit=500) if note else "",
            },
        )
        return disputes_store.get_dispute(conn, dispute_id)


def reopen_dispute(
    db: Database, *, actor: str, dispute_id: int, reason: str, reopened_on: str
) -> dict[str, Any]:
    """Put a withdrawn dispute back in the queue, with the reason it came back.

    A customer who withdrew because they were told the charge was right, and then
    found the delivery order, is a customer the desk should answer rather than
    ignore. Only a withdrawal is reopened, and the period goes back to disputed so
    it cannot be billed while the question is open again.
    """
    justification = require_text(reason, field="reason", limit=500)
    mover = require_text(actor, field="actor")
    day = format_date(parse_date(reopened_on, field="reopened_on"))
    with db.transaction() as conn:
        dispute = disputes_store.get_dispute(conn, dispute_id)
        if dispute["status"] != DisputeStatus.WITHDRAWN.value:
            raise DemurlyError(
                ErrorCode.DISPUTE_STATE,
                f"dispute #{dispute_id} is {dispute['status']}; only a withdrawn dispute is "
                "reopened",
                field="dispute",
            )
        disputes_store.reopen(
            conn, dispute_id=dispute_id, note=f"reopened on {day}: {justification}"
        )
        disputes_store.set_respond_by(conn, dispute_id=dispute_id, respond_by=None)
        periods.set_period_status(conn, int(dispute["period_id"]), PeriodStatus.DISPUTED)
        audit.record(
            conn,
            actor=mover,
            action="dispute.reopened",
            entity="dispute",
            entity_id=dispute_id,
            detail={"reason": justification, "reopened_on": day},
        )
        return disputes_store.get_dispute(conn, dispute_id)


def _period_status_after(
    decision: DisputeStatus, waiver_cents: int, amount_cents: int
) -> PeriodStatus:
    if decision is DisputeStatus.UPHELD and waiver_cents >= amount_cents:
        return PeriodStatus.WAIVED
    return PeriodStatus.CLOSED


def dispute_view(db: Database, dispute_id: int) -> dict[str, Any]:
    """One dispute with the period it contests."""
    conn = db.connection
    dispute = disputes_store.get_dispute(conn, dispute_id)
    return {"dispute": dispute, "period": periods.get_period(conn, int(dispute["period_id"]))}


def open_disputes(
    db: Database,
    *,
    customer_code: str | None = None,
    opened_on_or_after: str | None = None,
) -> list[dict[str, Any]]:
    """Every dispute still waiting for a decision, optionally for one customer or window."""
    return disputes_store.list_disputes(
        db.connection,
        status=DisputeStatus.OPEN,
        customer_code=customer_code,
        opened_on_or_after=opened_on_or_after,
    )
