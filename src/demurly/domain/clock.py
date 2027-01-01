"""The charge clock: from two moves to billable days and a price.

Demurrage counts the time a container sits at the terminal between discharge and
gate-out. Detention counts the time it spends outside between gate-out and empty
return. Free days come from the tariff, the counting basis comes from the tariff,
and the price comes from the tier table. A clock with no closing move is not a
zero charge - it is an unfinished clock, and the tool says so.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Any

from demurly.domain.calendar import billable_elapsed, holidays_for
from demurly.domain.containers import normalise_container_number
from demurly.domain.dates import parse_date
from demurly.domain.tariffs import Tier, average_daily_cents, load_tiers, price_days
from demurly.specs.enums import ChargeKind, DayBasis, MoveKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import customer_tariffs, equipment, tariffs
from demurly.store import moves as moves_store
from demurly.store import stops as stops_store
from demurly.store.db import Database
from demurly.store.tariff_terms import CARRIER, CUSTOMER, terms_on


@dataclass(frozen=True)
class ClockWindow:
    """The two moves that bound a charge clock."""

    kind: ChargeKind
    start_on: date
    end_on: date
    start_move: dict[str, Any]
    end_move: dict[str, Any]
    location_id: int


@dataclass(frozen=True)
class Pricing:
    """Everything a charge period is made of, before it is stored."""

    kind: ChargeKind
    elapsed_days: int
    free_days: int
    billable_days: int
    amount_cents: int
    day_basis: DayBasis
    tiers: tuple[Tier, ...]
    window: ClockWindow
    tariff_source: str = "carrier"
    customer_tariff_id: int | None = None

    @property
    def average_daily_cents(self) -> int:
        """Rounded average rate, for invoice line units."""
        return average_daily_cents(self.tiers, self.billable_days)

    def as_dict(self) -> dict[str, Any]:
        """Flat machine-readable form."""
        return {
            "charge_kind": self.kind.value,
            "start_on": self.window.start_on.isoformat(),
            "end_on": self.window.end_on.isoformat(),
            "elapsed_days": self.elapsed_days,
            "free_days": self.free_days,
            "billable_days": self.billable_days,
            "day_basis": self.day_basis.value,
            "amount_cents": self.amount_cents,
            "tariff_source": self.tariff_source,
        }


def find_window(
    conn: sqlite3.Connection, *, container_id: int, booking_id: int, kind: ChargeKind
) -> ClockWindow:
    """Locate the opening and closing moves of a clock or refuse as incomplete."""
    if kind is ChargeKind.DEMURRAGE:
        opening_kind, closing_kind = MoveKind.DISCHARGE, MoveKind.GATE_OUT
    else:
        opening_kind, closing_kind = MoveKind.GATE_OUT, MoveKind.EMPTY_RETURN
    opening = moves_store.first_move_after(
        conn, container_id=container_id, booking_id=booking_id, kind=opening_kind
    )
    if opening is None:
        raise DemurlyError(
            ErrorCode.PERIOD_INCOMPLETE,
            f"no {opening_kind.value} move has been recorded for this container",
            field="moves",
        )
    closing = moves_store.first_move_after(
        conn,
        container_id=container_id,
        booking_id=booking_id,
        kind=closing_kind,
    )
    if closing is None or closing["occurred_on"] < opening["occurred_on"]:
        raise DemurlyError(
            ErrorCode.PERIOD_INCOMPLETE,
            f"the {opening_kind.value} on {opening['occurred_on']} has no {closing_kind.value} yet",
            field="moves",
        )
    return ClockWindow(
        kind=kind,
        start_on=parse_date(opening["occurred_on"], field="occurred_on"),
        end_on=parse_date(closing["occurred_on"], field="occurred_on"),
        start_move=opening,
        end_move=closing,
        location_id=int(opening["location_id"]),
    )


def resolve_tariffs(
    conn: sqlite3.Connection,
    *,
    container: dict[str, Any],
    booking: dict[str, Any],
    kind: ChargeKind,
    on: date,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The carrier's published tariff plus the customer's negotiated override.

    Both are read as they stood on the day the clock started, so a price agreed
    today leaves the boxes already standing on the terms they arrived under.

    The carrier table must exist: it is the fallback every booking can be priced
    against and the row a charge period records. A negotiated tariff is optional
    and, when present, replaces the terms for this shipper only.
    """
    day = on.isoformat()
    carrier_tariff = terms_on(
        conn,
        CARRIER,
        tariffs.find_tariff(
            conn,
            carrier_id=int(container["carrier_id"]),
            container_type_id=int(container["type_id"]),
            charge_kind=kind,
        ),
        day,
    )
    negotiated = terms_on(
        conn,
        CUSTOMER,
        customer_tariffs.find_customer_tariff(
            conn,
            customer_id=int(booking["customer_id"]),
            container_type_id=int(container["type_id"]),
            charge_kind=kind,
            active_only=False,
        ),
        day,
    )
    if carrier_tariff is None:
        raise DemurlyError(
            ErrorCode.TARIFF_MISSING,
            f"no active {kind.value} tariff for {container['carrier_code']} "
            f"and {container['type_code']}",
            field="tariff",
        )
    return carrier_tariff, negotiated


def price_clock(
    conn: sqlite3.Connection,
    *,
    container: dict[str, Any],
    booking: dict[str, Any],
    kind: ChargeKind,
) -> Pricing:
    """Price a clock without writing anything, refusing a missing tariff."""
    window = find_window(
        conn, container_id=int(container["id"]), booking_id=int(booking["id"]), kind=kind
    )
    return price_window(conn, container=container, booking=booking, kind=kind, window=window)


def price_window(
    conn: sqlite3.Connection,
    *,
    container: dict[str, Any],
    booking: dict[str, Any],
    kind: ChargeKind,
    window: ClockWindow,
    original: dict[str, Any] | None = None,
) -> Pricing:
    """Price a window somebody else located.

    The accrual report prices a clock that has not closed yet, so the window it
    hands over ends on the day being reported rather than on a move. Everything
    after the window is the same arithmetic, which is why it lives here and not in
    two places that could drift apart.
    """
    if original is None:
        carrier_tariff, negotiated = resolve_tariffs(
            conn, container=container, booking=booking, kind=kind, on=window.start_on
        )
        tariff = carrier_tariff if negotiated is None else negotiated
    else:
        tariff = original
        negotiated = (
            None
            if original["customer_tariff_id"] is None
            else {"id": original["customer_tariff_id"]}
        )
    basis = DayBasis.parse(tariff["day_basis"], field="day_basis")
    holidays = holidays_for(conn, window.location_id) if basis is DayBasis.WORKING else frozenset()
    stops = [
        (parse_date(row["start_on"], field="start_on"), parse_date(row["end_on"], field="end_on"))
        for row in stops_store.stops_for_clock(
            conn,
            container_id=int(container["id"]),
            booking_id=int(booking["id"]),
            charge_kind=kind,
        )
    ]
    elapsed = billable_elapsed(
        window.start_on, window.end_on, basis=basis, holidays=holidays, stops=stops
    )
    adjustment = equipment.free_days_adjustment(
        conn, booking_id=int(booking["id"]), charge_kind=kind.value
    )
    free_days = max(0, int(tariff["free_days"]) + (adjustment if original is None else 0))
    billable = max(0, elapsed - free_days)
    tiers = load_tiers(tariff["tiers_json"])
    amount = price_days(tiers, billable)
    return Pricing(
        kind=kind,
        elapsed_days=elapsed,
        free_days=free_days,
        billable_days=billable,
        amount_cents=amount,
        day_basis=basis,
        tiers=tiers,
        window=window,
        tariff_source="customer" if negotiated is not None else "carrier",
        customer_tariff_id=None if negotiated is None else int(negotiated["id"]),
    )


def preview_period(
    db: Database, *, container_number: str, booking_code: str, kind: ChargeKind
) -> Pricing:
    """Price a clock without storing it, for a desk that wants to check first."""
    conn = db.connection
    container = equipment.get_container(conn, normalise_container_number(container_number))
    booking = equipment.get_booking(conn, booking_code)
    return price_clock(conn, container=container, booking=booking, kind=kind)
