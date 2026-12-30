"""What the equipment still standing is costing, before the bill exists.

The unbilled report answers for closed periods nobody invoiced yet. This one
answers the harder question a controller asks when a customer rings about a
container that has not come back: if it were returned today, what would the bill
be. It is the same arithmetic as a period, priced against the day being reported
instead of against a move that has not happened.
"""

from __future__ import annotations

from typing import Any

from demurly.domain.clock import ClockWindow, price_window
from demurly.domain.dates import days_between, format_date, parse_date
from demurly.domain.money import format_cents
from demurly.specs.enums import ChargeKind, MoveKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store import equipment
from demurly.store import moves as moves_store
from demurly.store.db import Database

KIND_FOR_OPENING = {
    MoveKind.DISCHARGE.value: ChargeKind.DEMURRAGE,
    MoveKind.GATE_OUT.value: ChargeKind.DETENTION,
}


def accrual(
    db: Database,
    *,
    as_of: str,
    customer_code: str | None = None,
    min_amount_cents: int = 0,
    min_days: int = 0,
    kind: str | None = None,
    booking_code: str | None = None,
) -> dict[str, Any]:
    """Price every clock that is still running on the day being reported.

    A clock whose tariff is missing is reported rather than dropped: an open
    container nobody can price is the one a controller has to look at first, and
    hiding it would make the total look smaller than the exposure.
    """
    day = parse_date(as_of, field="as_of")
    wanted = None if customer_code is None else customer_code.strip().upper()
    if kind is not None and kind not in {item.value for item in ChargeKind}:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"charge kind must be demurrage or detention; got {kind}",
            field="kind",
        )
    conn = db.connection
    rows: list[dict[str, Any]] = []
    unpriced: list[dict[str, Any]] = []
    carriers = _carrier_by_booking(db)
    by_booking: dict[str, dict[str, Any]] = {}
    for clock in moves_store.open_clocks(conn):
        charge_kind = KIND_FOR_OPENING.get(str(clock["opening_kind"]))
        if charge_kind is None:
            continue
        if kind is not None and charge_kind.value != kind:
            continue
        if wanted is not None and str(clock["customer_code"]).upper() != wanted:
            continue
        if booking_code is not None and str(clock["booking_code"]) != booking_code.strip().upper():
            continue
        opened = parse_date(clock["opened_on"], field="opened_on")
        elapsed = max(0, days_between(opened, day))
        if elapsed < min_days:
            continue
        container = equipment.get_container(conn, str(clock["container_number"]))
        booking = equipment.get_booking(conn, str(clock["booking_code"]))
        window = ClockWindow(
            kind=charge_kind,
            start_on=opened,
            end_on=day,
            start_move={},
            end_move={},
            location_id=int(clock["location_id"]),
        )
        try:
            priced = price_window(
                conn, container=container, booking=booking, kind=charge_kind, window=window
            )
        except DemurlyError as refused:
            unpriced.append(
                {
                    "container": clock["container_number"],
                    "booking": clock["booking_code"],
                    "customer": clock["customer_code"],
                    "charge_kind": charge_kind.value,
                    "opened_on": clock["opened_on"],
                    "days_open": elapsed,
                    "reason": refused.detail,
                }
            )
            continue
        if priced.amount_cents < min_amount_cents:
            continue
        rows.append(
            {
                "container": clock["container_number"],
                "container_type": clock["type_code"],
                "booking": clock["booking_code"],
                "customer": clock["customer_code"],
                "carrier": carriers.get(str(clock["booking_code"]), "carrier not recorded"),
                "charge_kind": charge_kind.value,
                "opened_on": clock["opened_on"],
                "days_open": elapsed,
                "free_days": priced.free_days,
                "billable_days": priced.billable_days,
                "accrued_cents": priced.amount_cents,
                "accrued": format_cents(priced.amount_cents),
                "average_daily": format_cents(priced.average_daily_cents),
                "tariff_source": priced.tariff_source,
            }
        )
    rows.sort(key=lambda row: (-int(row["accrued_cents"]), str(row["container"])))
    by_customer: dict[str, dict[str, Any]] = {}
    for row in rows:
        bucket = by_customer.setdefault(
            str(row["customer"]),
            {"customer": row["customer"], "containers": 0, "accrued_cents": 0, "oldest_days": 0},
        )
        bucket["containers"] = int(bucket["containers"]) + 1
        bucket["accrued_cents"] = int(bucket["accrued_cents"]) + int(row["accrued_cents"])
        bucket["oldest_days"] = max(int(bucket["oldest_days"]), int(row["days_open"]))
    customers = [
        {
            "customer": bucket["customer"],
            "containers": bucket["containers"],
            "accrued": format_cents(int(bucket["accrued_cents"])),
            "accrued_cents": int(bucket["accrued_cents"]),
            "oldest_days": bucket["oldest_days"],
        }
        for bucket in by_customer.values()
    ]
    customers.sort(key=lambda row: -int(row["accrued_cents"]))
    by_type: dict[str, dict[str, Any]] = {}
    for row in rows:
        bucket = by_type.setdefault(
            str(row["container_type"]),
            {"container_type": row["container_type"], "containers": 0, "accrued_cents": 0},
        )
        bucket["containers"] = int(bucket["containers"]) + 1
        bucket["accrued_cents"] = int(bucket["accrued_cents"]) + int(row["accrued_cents"])
    types = [
        {
            "container_type": bucket["container_type"],
            "containers": bucket["containers"],
            "accrued": format_cents(int(bucket["accrued_cents"])),
            "accrued_cents": int(bucket["accrued_cents"]),
        }
        for bucket in by_type.values()
    ]
    types.sort(key=lambda row: -int(row["accrued_cents"]))
    for row in rows:
        bucket = by_booking.setdefault(
            str(row["booking"]),
            {
                "booking": row["booking"],
                "customer": row["customer"],
                "containers": 0,
                "accrued_cents": 0,
            },
        )
        bucket["containers"] = int(bucket["containers"]) + 1
        bucket["accrued_cents"] = int(bucket["accrued_cents"]) + int(row["accrued_cents"])
    bookings = [
        {
            "booking": bucket["booking"],
            "customer": bucket["customer"],
            "containers": bucket["containers"],
            "accrued": format_cents(int(bucket["accrued_cents"])),
            "accrued_cents": int(bucket["accrued_cents"]),
        }
        for bucket in by_booking.values()
    ]
    bookings.sort(key=lambda row: -int(row["accrued_cents"]))
    total = sum(int(row["accrued_cents"]) for row in rows)
    demurrage = sum(int(row["accrued_cents"]) for row in rows if row["charge_kind"] == "demurrage")
    return {
        "as_of": format_date(day),
        "customer": wanted,
        "booking": booking_code,
        "kind": kind,
        "clocks": rows,
        "count": len(rows),
        "accrued_cents": total,
        "accrued": format_cents(total),
        "demurrage": format_cents(demurrage),
        "detention": format_cents(total - demurrage),
        "unpriced": unpriced,
        "unpriced_count": len(unpriced),
        "by_customer": customers,
        "by_carrier": _by_carrier(rows),
        "by_container_type": types,
        "by_booking": bookings,
        "min_days": min_days,
    }


__all__ = ["accrual"]


def _carrier_by_booking(db: Database) -> dict[str, str]:
    """The carrier each booking belongs to, so a running clock can be attributed.

    The clock rows carry the customer because the money is owed by them; the
    carrier is what decides how long the free time was, so the exposure report
    needs it joined on.
    """
    from demurly.store.query import fetch_all

    rows = fetch_all(
        db.connection,
        """
        SELECT b.code AS booking_code, ca.code AS carrier_code
        FROM bookings b JOIN carriers ca ON ca.id = b.carrier_id
        """,
        {},
    )
    return {str(row["booking_code"]): str(row["carrier_code"]) for row in rows}


def _by_carrier(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Running clocks grouped by the carrier whose free time set them going."""
    buckets: dict[str, dict[str, Any]] = {}
    for row in rows:
        carrier = str(row["carrier"])
        bucket = buckets.setdefault(
            carrier,
            {"carrier": carrier, "containers": 0, "accrued_cents": 0, "oldest_days": 0},
        )
        bucket["containers"] = int(bucket["containers"]) + 1
        bucket["accrued_cents"] = int(bucket["accrued_cents"]) + int(row["accrued_cents"])
        bucket["oldest_days"] = max(int(bucket["oldest_days"]), int(row["days_open"]))
    out = [
        {
            "carrier": bucket["carrier"],
            "containers": bucket["containers"],
            "accrued": format_cents(int(bucket["accrued_cents"])),
            "accrued_cents": int(bucket["accrued_cents"]),
            "oldest_days": bucket["oldest_days"],
        }
        for bucket in buckets.values()
    ]
    out.sort(key=lambda row: -int(row["accrued_cents"]))
    return out
