"""Bookings and free-time adjustments: the booking lifecycle.

A booking opens against a customer and a carrier, takes moves, and closes when
the desk says it is done. Closing refuses while a container still has an open
clock, because a closed booking that still accrues demurrage is a bill nobody
will send.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.containers import normalise_container_number
from demurly.domain.dates import format_date, parse_date
from demurly.domain.identifiers import require_text
from demurly.domain.rebilling import clocks_to_put_right
from demurly.specs.enums import BookingStatus, ChargeKind, ContainerStatus
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, equipment, organisation
from demurly.store.db import Database
from demurly.store.query import find_one


def open_booking(
    db: Database,
    *,
    actor: str,
    code: str,
    customer_code: str,
    carrier_code: str,
    bl_number: str,
    vessel: str,
    voyage: str,
    opened_on: str,
) -> dict[str, Any]:
    """Open a booking for a customer with a carrier."""
    with db.transaction() as conn:
        customer = organisation.get_customer(conn, customer_code)
        carrier = organisation.get_carrier(conn, carrier_code)
        booking_id = equipment.create_booking(
            conn,
            code=code,
            customer_id=int(customer["id"]),
            carrier_id=int(carrier["id"]),
            bl_number=bl_number,
            vessel=vessel,
            voyage=voyage,
            opened_on=opened_on,
        )
        audit.record(
            conn,
            actor=actor,
            action="booking.opened",
            entity="booking",
            entity_id=booking_id,
            detail={"code": code.strip().upper(), "customer": customer["code"]},
        )
        return equipment.get_booking(conn, code.strip().upper())


def close_booking(
    db: Database, *, actor: str, code: str, closed_on: str, force: bool = False
) -> dict[str, Any]:
    """Close a booking once every container on it has returned or been retired."""
    with db.transaction() as conn:
        booking = equipment.get_booking(conn, code)
        if booking["status"] == BookingStatus.CLOSED.value:
            raise _closed_booking(booking["code"])
        open_clock = find_one(
            conn,
            """
            SELECT c.number FROM moves m
            JOIN containers c ON c.id = m.container_id
            WHERE m.booking_id = :booking
              AND c.status IN ('discharged', 'gated_out')
              AND m.booking_id = (SELECT n.booking_id FROM moves n WHERE n.container_id = c.id
                                      ORDER BY n.occurred_on DESC, n.id DESC LIMIT 1)
            LIMIT 1
            """,
            {"booking": int(booking["id"])},
        )
        if open_clock is not None and not force:
            raise DemurlyError(
                ErrorCode.CONTAINER_IN_USE,
                f"container {open_clock['number']} still has an open clock on this booking",
                field="booking",
            )
        day = format_date(parse_date(closed_on, field="closed_on"))
        equipment.set_booking_status(conn, int(booking["id"]), BookingStatus.CLOSED, closed_on=day)
        audit.record(
            conn,
            actor=actor,
            action="booking.closed",
            entity="booking",
            entity_id=int(booking["id"]),
            detail={"code": booking["code"], "closed_on": day, "forced": force},
        )
        return equipment.get_booking_by_id(conn, int(booking["id"]))


def _closed_booking(code: str) -> DemurlyError:
    return DemurlyError(
        ErrorCode.BOOKING_CLOSED, f"booking {code} is already closed", field="booking"
    )


def retire_container(db: Database, *, actor: str, number: str, reason: str) -> dict[str, Any]:
    """Retire equipment that has no clock running and no future moves."""
    from demurly.store.query import find_one

    checked = normalise_container_number(number)
    with db.transaction() as conn:
        container = equipment.get_container(conn, checked)
        if container["status"] == ContainerStatus.RETIRED.value:
            raise DemurlyError(
                ErrorCode.TRANSITION_BLOCKED,
                f"{checked} is already retired",
                field="container",
            )
        open_clock = find_one(
            conn,
            """
            SELECT b.code FROM moves m JOIN bookings b ON b.id = m.booking_id
            WHERE b.status = 'open' AND m.container_id = :container
            ORDER BY m.occurred_on DESC, m.id DESC LIMIT 1
            """,
            {"container": int(container["id"])},
        )
        if open_clock is not None and container["status"] in {
            ContainerStatus.DISCHARGED.value,
            ContainerStatus.GATED_OUT.value,
        }:
            raise DemurlyError(
                ErrorCode.CONTAINER_IN_USE,
                f"{checked} still has an open clock on booking {open_clock['code']}",
                field="container",
            )
        justification = require_text(reason, field="reason", limit=500)
        equipment.set_container_status(conn, int(container["id"]), ContainerStatus.RETIRED)
        audit.record(
            conn,
            actor=actor,
            action="container.retired",
            entity="container",
            entity_id=int(container["id"]),
            detail={"number": checked, "reason": justification},
        )
        return equipment.get_container(conn, checked)


def adjust_free_days(
    db: Database,
    *,
    actor: str,
    code: str,
    kind: ChargeKind,
    days: int,
    reason: str,
) -> dict[str, Any]:
    """Record a negotiated change to a booking's free time, positive or negative."""
    if days == 0 or not -365 <= days <= 365:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"a free-day adjustment is a non-zero number of days within 365; got {days}",
            field="days",
        )
    with db.transaction() as conn:
        booking = equipment.get_booking(conn, code)
        if booking["status"] != BookingStatus.OPEN.value:
            raise DemurlyError(
                ErrorCode.BOOKING_CLOSED,
                f"booking {booking['code']} is closed; free time cannot change",
                field="booking",
            )
        justification = require_text(reason, field="reason", limit=500)
        equipment.add_booking_free_days(
            conn,
            booking_id=int(booking["id"]),
            charge_kind=kind.value,
            days=days,
            reason=justification,
            created_by=require_text(actor, field="actor"),
        )
        total = equipment.free_days_adjustment(
            conn, booking_id=int(booking["id"]), charge_kind=kind.value
        )
        audit.record(
            conn,
            actor=actor,
            action="booking.free_days",
            entity="booking",
            entity_id=int(booking["id"]),
            detail={"kind": kind.value, "days": days, "reason": justification, "total": total},
        )
        return {
            "booking": booking["code"],
            "charge_kind": kind.value,
            "days": days,
            "adjustment_total": total,
            "reason": justification,
            "priced_before": clocks_to_put_right(conn, booking_id=int(booking["id"]), kind=kind),
        }
