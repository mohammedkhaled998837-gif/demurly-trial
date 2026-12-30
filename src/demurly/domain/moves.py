"""Recording equipment moves and keeping the container state honest.

A move is the only way a container's status changes. Each kind has a
precondition and an effect, and a move may never be dated before the previous
move on the same booking. That ordering is what makes the two clocks - terminal
time and outside time - unambiguous.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from demurly.domain.containers import normalise_container_number
from demurly.domain.dates import format_date, parse_date
from demurly.domain.identifiers import require_text
from demurly.specs.enums import BookingStatus, ContainerStatus, MoveKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, equipment, organisation
from demurly.store import moves as moves_store
from demurly.store.db import Database

PRECONDITION: dict[MoveKind, frozenset[ContainerStatus]] = {
    MoveKind.DISCHARGE: frozenset({ContainerStatus.IN_TRANSIT}),
    MoveKind.GATE_OUT: frozenset({ContainerStatus.DISCHARGED}),
    MoveKind.GATE_IN: frozenset({ContainerStatus.GATED_OUT}),
    MoveKind.EMPTY_RETURN: frozenset({ContainerStatus.GATED_OUT}),
}

EFFECT: dict[MoveKind, ContainerStatus] = {
    MoveKind.DISCHARGE: ContainerStatus.DISCHARGED,
    MoveKind.GATE_OUT: ContainerStatus.GATED_OUT,
    MoveKind.GATE_IN: ContainerStatus.GATED_OUT,
    MoveKind.EMPTY_RETURN: ContainerStatus.RETURNED,
}


@dataclass(frozen=True)
class MoveOutcome:
    """The stored move and the container state it produced."""

    move: dict[str, Any]
    container_status: str
    closed_clock: str | None


def record_move(
    db: Database,
    *,
    actor: str,
    container_number: str,
    booking_code: str,
    kind: MoveKind,
    location_code: str,
    occurred_on: str,
    note: str = "",
) -> MoveOutcome:
    """Validate and store one move, updating the container status."""
    number = normalise_container_number(container_number)
    with db.transaction() as conn:
        container = equipment.get_container(conn, number)
        booking = _open_booking(conn, booking_code)
        _same_carrier(container, booking, number)
        location = organisation.get_location(conn, location_code)
        day = format_date(parse_date(occurred_on, field="occurred_on"))
        _allowed_here(conn, container, booking, kind, number)
        _not_before_the_last(conn, container, booking, kind, day)
        move_id = moves_store.insert_move(
            conn,
            container_id=int(container["id"]),
            booking_id=int(booking["id"]),
            kind=kind,
            location_id=int(location["id"]),
            occurred_on=day,
            note=require_text(note, field="note") if note else "",
        )
        equipment.set_container_status(conn, int(container["id"]), EFFECT[kind])
        audit.record(
            conn,
            actor=actor,
            action=f"move.{kind.value}",
            entity="container",
            entity_id=int(container["id"]),
            detail={
                "number": number,
                "booking": booking["code"],
                "on": day,
                "location": location["code"],
            },
        )
        return MoveOutcome(
            move=moves_store.get_move_by_id(conn, move_id),
            container_status=EFFECT[kind].value,
            closed_clock=kind.value if kind in {MoveKind.GATE_OUT, MoveKind.EMPTY_RETURN} else None,
        )


def _open_booking(conn: Any, booking_code: str) -> dict[str, Any]:
    """The booking the move belongs to, refused when it is closed."""
    booking = equipment.get_booking(conn, booking_code)
    if booking["status"] != BookingStatus.OPEN.value:
        raise DemurlyError(
            ErrorCode.BOOKING_CLOSED,
            f"booking {booking['code']} is closed and takes no further moves",
            field="booking",
        )
    return booking


def _same_carrier(container: dict[str, Any], booking: dict[str, Any], number: str) -> None:
    """Refuse a container that belongs to another carrier than the booking's."""
    if int(container["carrier_id"]) != int(booking["carrier_id"]):
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"{number} belongs to carrier {container['carrier_code']}, "
            f"not to booking {booking['code']}'s carrier",
            field="booking",
        )


def _allowed_here(
    conn: Any,
    container: dict[str, Any],
    booking: dict[str, Any],
    kind: MoveKind,
    number: str,
) -> None:
    """Refuse a move the container's state does not allow, and a second cycle."""
    if kind is MoveKind.DISCHARGE:
        _refuse_second_cycle(
            conn,
            container_id=int(container["id"]),
            booking_id=int(booking["id"]),
            number=number,
        )
    status = ContainerStatus.parse(container["status"], field="status")
    if status not in PRECONDITION[kind]:
        raise DemurlyError(
            ErrorCode.EVENT_ORDER,
            f"a {kind.value} needs the container to be "
            f"{', '.join(sorted(item.value for item in PRECONDITION[kind]))}; "
            f"{number} is {status.value}",
            field="kind",
        )


def _not_before_the_last(
    conn: Any,
    container: dict[str, Any],
    booking: dict[str, Any],
    kind: MoveKind,
    day: str,
) -> None:
    """Refuse a move dated before the one that came before it."""
    previous = moves_store.last_move(
        conn, container_id=int(container["id"]), booking_id=int(booking["id"])
    )
    if previous is not None and day < previous["occurred_on"]:
        raise DemurlyError(
            ErrorCode.EVENT_ORDER,
            f"a {kind.value} on {day} precedes the {previous['kind']} on {previous['occurred_on']}",
            field="occurred_on",
        )


def move_history(db: Database, container_number: str) -> dict[str, Any]:
    """A container with its full move history."""
    conn = db.connection
    number = normalise_container_number(container_number)
    container = equipment.get_container(conn, number)
    return {
        "container": container,
        "moves": moves_store.list_moves(conn, container_id=int(container["id"]), limit=500),
    }


def _refuse_second_cycle(conn: Any, *, container_id: int, booking_id: int, number: str) -> None:
    """One container makes one equipment cycle per booking; a second needs its own booking."""
    completed = moves_store.first_move_after(
        conn,
        container_id=container_id,
        booking_id=booking_id,
        kind=MoveKind.EMPTY_RETURN,
    )
    if completed is not None:
        raise DemurlyError(
            ErrorCode.EVENT_ORDER,
            f"{number} already completed a cycle on this booking with the empty return on "
            f"{completed['occurred_on']}; open a new booking for a new cycle",
            field="kind",
        )
