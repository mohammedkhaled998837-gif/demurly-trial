"""Pricing a clock into a stored charge period.

`clock.py` answers what a container's clock is worth; this writes that answer
down as a period, which is the step a desk takes when it bills. Kept apart so the
pricing stays readable and the storing has one home.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.clock import Pricing, price_clock, resolve_tariffs
from demurly.domain.containers import normalise_container_number
from demurly.domain.tariffs import serialise_tiers
from demurly.specs.enums import ChargeKind, PeriodStatus
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, equipment, periods
from demurly.store.db import Database


def compute_period(
    db: Database,
    *,
    actor: str,
    container_number: str,
    booking_code: str,
    kind: ChargeKind,
) -> dict[str, Any]:
    """Price a clock and store it as a charge period."""
    number = normalise_container_number(container_number)
    with db.transaction() as conn:
        container = equipment.get_container(conn, number)
        booking = equipment.get_booking(conn, booking_code)
        pricing = price_clock(conn, container=container, booking=booking, kind=kind)
        start_on = pricing.window.start_on.isoformat()
        _refuse_overlap(conn, container=container, kind=kind, start_on=start_on)
        carrier_tariff, _ = resolve_tariffs(
            conn, container=container, booking=booking, kind=kind, on=pricing.window.start_on
        )
        status = PeriodStatus.CLOSED if pricing.billable_days else PeriodStatus.NO_CHARGE
        retracted = periods.find_void_period_for_clock(
            conn, container_id=int(container["id"]), charge_kind=kind, start_on=start_on
        )
        # A corrected starting move changes the key of the same retracted clock.
        if retracted is None:
            old = conn.execute(
                """SELECT id FROM charge_periods WHERE booking_id=?
                AND container_id=? AND charge_kind=? AND status='void' ORDER BY id DESC LIMIT 1""",
                (booking["id"], container["id"], kind.value),
            ).fetchone()
            if old is not None:
                retracted = dict(old)
        if retracted is not None:
            return _revive_period(
                conn,
                actor=actor,
                number=number,
                kind=kind,
                period_id=int(retracted["id"]),
                tariff_id=int(carrier_tariff["id"]),
                pricing=pricing,
                status=status,
            )
        period_id = periods.insert_period(
            conn,
            container_id=int(container["id"]),
            booking_id=int(booking["id"]),
            charge_kind=kind,
            tariff_id=int(carrier_tariff["id"]),
            customer_tariff_id=pricing.customer_tariff_id,
            start_on=start_on,
            end_on=pricing.window.end_on.isoformat(),
            elapsed_days=pricing.elapsed_days,
            free_days=pricing.free_days,
            billable_days=pricing.billable_days,
            amount_cents=pricing.amount_cents,
        )
        periods.set_period_status(conn, period_id, status)
        remember_terms(conn, period_id, pricing)
        _record(
            conn,
            actor=actor,
            action="period.computed",
            period_id=period_id,
            number=number,
            kind=kind,
            pricing=pricing,
        )
        return periods.get_period(conn, period_id)


def remember_terms(conn: Any, period_id: int, pricing: Pricing) -> None:
    """Keep the terms a period was priced on, which may have been replaced since."""
    conn.execute(
        "UPDATE period_terms SET day_basis=?,tiers_json=? WHERE period_id=?",
        (pricing.day_basis.value, serialise_tiers(pricing.tiers), period_id),
    )


def _refuse_overlap(
    conn: Any, *, container: dict[str, Any], kind: ChargeKind, start_on: str
) -> None:
    """Refuse a second period for a clock that is already covered."""
    existing = periods.find_period_for_clock(
        conn, container_id=int(container["id"]), charge_kind=kind, start_on=start_on
    )
    if existing is not None:
        raise DemurlyError(
            ErrorCode.PERIOD_OVERLAP,
            f"period #{existing['id']} already covers {kind.value} from {start_on}",
            field="container",
        )


def _revive_period(
    conn: Any,
    *,
    actor: str,
    number: str,
    kind: ChargeKind,
    period_id: int,
    tariff_id: int,
    pricing: Any,
    status: PeriodStatus,
) -> dict[str, Any]:
    """Price a period that was voided back into the ledger, rather than adding one."""
    periods.update_period_pricing(
        conn,
        period_id=period_id,
        tariff_id=tariff_id,
        customer_tariff_id=pricing.customer_tariff_id,
        start_on=pricing.window.start_on.isoformat(),
        end_on=pricing.window.end_on.isoformat(),
        elapsed_days=pricing.elapsed_days,
        free_days=pricing.free_days,
        billable_days=pricing.billable_days,
        amount_cents=pricing.amount_cents,
        status=status,
    )
    remember_terms(conn, period_id, pricing)
    _record(
        conn,
        actor=actor,
        action="period.recomputed",
        period_id=period_id,
        number=number,
        kind=kind,
        pricing=pricing,
    )
    return periods.get_period(conn, period_id)


def _record(
    conn: Any,
    *,
    actor: str,
    action: str,
    period_id: int,
    number: str,
    kind: ChargeKind,
    pricing: Any,
) -> None:
    """Write the audit entry a computed or recomputed period leaves."""
    audit.record(
        conn,
        actor=actor,
        action=action,
        entity="period",
        entity_id=period_id,
        detail={
            "container": number,
            "kind": kind.value,
            "billable_days": pricing.billable_days,
            "amount_cents": pricing.amount_cents,
        },
    )
