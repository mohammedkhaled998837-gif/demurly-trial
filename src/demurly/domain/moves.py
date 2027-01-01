"""Recording equipment moves and keeping the container state honest.

A move is the only way a container's status changes. Each kind has a
precondition and an effect, and a move may never be dated before the previous
move of the same container. That ordering is what makes the two clocks - terminal
time and outside time - unambiguous.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from demurly.domain.containers import normalise_container_number
from demurly.domain.dates import event_date, format_date
from demurly.domain.identifiers import require_text
from demurly.specs.enums import BookingStatus, ContainerStatus, MoveKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import audit, equipment, organisation
from demurly.store import moves as moves_store
from demurly.store.db import Database

PRECONDITION: dict[MoveKind, frozenset[ContainerStatus]] = {
    MoveKind.DISCHARGE: frozenset({ContainerStatus.IN_TRANSIT, ContainerStatus.RETURNED}),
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


#: The clocks that end on a move, and so the charges that rest on it.
CLOSES: dict[MoveKind, tuple[str, ...]] = {
    MoveKind.GATE_OUT: ("demurrage",),
    MoveKind.EMPTY_RETURN: ("detention",),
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
        day = format_date(event_date(occurred_on, field="occurred_on"))
        _allowed_here(conn, container, booking, kind, number)
        _not_before_the_last(conn, container, kind, day)
        move_id = moves_store.insert_move(
            conn,
            container_id=int(container["id"]),
            booking_id=int(booking["id"]),
            kind=kind,
            location_id=int(location["id"]),
            occurred_on=day,
            note=require_text(note, field="note") if note else "",
        )
        conn.execute("UPDATE moves SET recorded_by=? WHERE id=?", (actor, move_id))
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
    else:
        _same_trip(conn, container=container, booking=booking, kind=kind, number=number)
    status = ContainerStatus.parse(container["status"], field="status")
    if status not in PRECONDITION[kind]:
        raise DemurlyError(
            ErrorCode.EVENT_ORDER,
            f"a {kind.value} needs the container to be "
            f"{', '.join(sorted(item.value for item in PRECONDITION[kind]))}; "
            f"{number} is {status.value}. Use move list --container {number}, then "
            "move correct --id ID --on DAY --actor CLERK --reason REASON for a wrong date.",
            field="kind",
        )


def _same_trip(
    conn: Any, *, container: dict[str, Any], booking: dict[str, Any], kind: MoveKind, number: str
) -> None:
    """Keep a trip on the booking it was discharged on, so its customer gets the bill."""
    previous = moves_store.last_move(conn, container_id=int(container["id"]))
    if previous is None or previous["kind"] == MoveKind.EMPTY_RETURN.value:
        return
    if int(previous["booking_id"]) != int(booking["id"]):
        code = conn.execute(
            "SELECT code FROM bookings WHERE id=?", (previous["booking_id"],)
        ).fetchone()[0]
        raise DemurlyError(
            ErrorCode.EVENT_ORDER,
            f"{number} is on booking {code} since the {previous['kind']} on "
            f"{previous['occurred_on']}. Record the {kind.value} with --booking {code}. If that "
            f"move is the wrong one use move remove --id {previous['id']} --reason REASON "
            "--actor CLERK.",
            field="booking",
        )


def _not_before_the_last(
    conn: Any,
    container: dict[str, Any],
    kind: MoveKind,
    day: str,
) -> None:
    """Refuse a move dated before the one that came before it."""
    previous = moves_store.last_move(conn, container_id=int(container["id"]))
    if previous is not None and day < previous["occurred_on"]:
        raise DemurlyError(
            ErrorCode.EVENT_ORDER,
            f"a {kind.value} on {day} precedes the {previous['kind']} on {previous['occurred_on']}",
            field="occurred_on",
        )


def remove_move(db: Database, *, actor: str, move_id: int, reason: str) -> dict[str, Any]:
    """Take back a container's newest move, recorded on the wrong box or booking.

    Only the newest move can go, so the order of the others stands, and only while no
    charge rests on it. The audit trail keeps the whole entry with the reason.
    """
    actor = audit.require_actor(actor)
    justification = require_text(reason, field="reason", limit=500)
    with db.transaction() as conn:
        move = moves_store.get_move_by_id(conn, move_id)
        newest = moves_store.last_move(conn, container_id=int(move["container_id"]))
        if newest is not None and int(newest["id"]) != move_id:
            raise DemurlyError(
                ErrorCode.EVENT_ORDER,
                f"{newest['kind']} #{newest['id']} on {newest['occurred_on']} came after it. "
                f"Use move remove --id {newest['id']} first, or move correct for a wrong day.",
                field="id",
            )
        for period in conn.execute(
            """SELECT p.id,p.charge_kind,v.number FROM charge_periods p
            LEFT JOIN invoice_lines l ON l.period_id=p.id
            LEFT JOIN invoices v ON v.id=l.invoice_id
            WHERE p.container_id=? AND p.booking_id=? AND p.status!='void'
            AND (v.id IS NULL OR v.status!='void')""",
            (move["container_id"], move["booking_id"]),
        ):
            if period["charge_kind"] in CLOSES.get(MoveKind(move["kind"]), ()):
                first = (
                    f"invoice void --number {period['number']}, then " if period["number"] else ""
                )
                raise DemurlyError(
                    ErrorCode.INVALID_VALUE,
                    f"{period['charge_kind']} period #{period['id']} is priced on this move. Use "
                    f"{first}clock void --period {period['id']} --reason REASON --actor CLERK.",
                    field="id",
                )
        changes = [
            dict(row)
            for row in conn.execute("SELECT * FROM move_changes WHERE move_id=?", (move_id,))
        ]
        conn.execute("DELETE FROM move_changes WHERE move_id=?", (move_id,))
        conn.execute("DELETE FROM moves WHERE id=?", (move_id,))
        previous = moves_store.last_move(conn, container_id=int(move["container_id"]))
        status = (
            ContainerStatus.IN_TRANSIT if previous is None else EFFECT[MoveKind(previous["kind"])]
        )
        container = equipment.get_container(conn, move["container_number"])
        if container["status"] != ContainerStatus.RETIRED.value:
            equipment.set_container_status(conn, int(container["id"]), status)
        audit.record(
            conn,
            actor=actor,
            action="move.removed",
            entity="container",
            entity_id=int(container["id"]),
            detail={"move": dict(move), "changes": changes, "reason": justification},
        )
        return {
            "removed": move_id,
            "container": move["container_number"],
            "kind": move["kind"],
            "occurred_on": move["occurred_on"],
            "container_status": status.value,
        }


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
