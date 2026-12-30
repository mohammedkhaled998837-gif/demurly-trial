"""Recording a stopped clock: the days a container was not the customer's to return."""

from __future__ import annotations

from typing import Any

from demurly.domain.clock import find_window
from demurly.domain.containers import normalise_container_number
from demurly.domain.identifiers import require_text
from demurly.specs.enums import ChargeKind
from demurly.store import audit, equipment
from demurly.store import stops as stops_store
from demurly.store.db import Database


def record_stop(
    db: Database,
    *,
    actor: str,
    container_number: str,
    booking_code: str,
    kind: ChargeKind,
    start_on: str,
    end_on: str,
    reason: str,
) -> dict[str, Any]:
    """Record a stopped window, refusing one that sits outside the clock entirely."""
    number = normalise_container_number(container_number)
    justification = require_text(reason, field="reason", limit=500)
    with db.transaction() as conn:
        container = equipment.get_container(conn, number)
        booking = equipment.get_booking(conn, booking_code)
        window = find_window(
            conn, container_id=int(container["id"]), booking_id=int(booking["id"]), kind=kind
        )
        existing = stops_store.stops_for_clock(
            conn,
            container_id=int(container["id"]),
            booking_id=int(booking["id"]),
            charge_kind=kind,
        )
        stop_id = stops_store.insert_stop(
            conn,
            container_id=int(container["id"]),
            booking_id=int(booking["id"]),
            charge_kind=kind,
            start_on=start_on,
            end_on=end_on,
            reason=justification,
            created_by=actor,
        )
        record = next(
            row
            for row in stops_store.stops_for_clock(
                conn,
                container_id=int(container["id"]),
                booking_id=int(booking["id"]),
                charge_kind=kind,
            )
            if int(row["id"]) == stop_id
        )
        audit.record(
            conn,
            actor=actor,
            action="clock.stopped",
            entity="container",
            entity_id=int(container["id"]),
            detail={
                "container": container["number"],
                "kind": kind.value,
                "start_on": record["start_on"],
                "end_on": record["end_on"],
                "reason": justification,
            },
        )
        return {
            "stop": record,
            "clock": {
                "kind": kind.value,
                "start_on": window.start_on.isoformat(),
                "end_on": window.end_on.isoformat(),
            },
            "other_stops": len(existing),
        }


def clock_stops(
    db: Database, *, container_number: str, booking_code: str, kind: ChargeKind
) -> list[dict[str, Any]]:
    """Every stop recorded against one clock."""
    conn = db.connection
    container = equipment.get_container(conn, normalise_container_number(container_number))
    booking = equipment.get_booking(conn, booking_code)
    return stops_store.stops_for_clock(
        conn,
        container_id=int(container["id"]),
        booking_id=int(booking["id"]),
        charge_kind=kind,
    )
