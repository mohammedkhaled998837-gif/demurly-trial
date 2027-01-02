"""Charge periods: the priced windows a booking is billed from."""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.specs.enums import ChargeKind, PeriodStatus
from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all, fetch_one, find_one


def insert_period(
    conn: sqlite3.Connection,
    *,
    container_id: int,
    booking_id: int,
    charge_kind: ChargeKind,
    tariff_id: int,
    customer_tariff_id: int | None,
    start_on: str,
    end_on: str,
    elapsed_days: int,
    free_days: int,
    billable_days: int,
    amount_cents: int,
) -> int:
    """Insert a computed charge period."""
    return execute(
        conn,
        """
        INSERT INTO charge_periods
            (container_id, booking_id, charge_kind, tariff_id, customer_tariff_id,
             start_on, end_on, elapsed_days, free_days, billable_days, amount_cents,
             status, computed_at, created_at)
        VALUES (:container, :booking, :kind, :tariff, :negotiated, :start, :end,
                :elapsed, :free, :billable, :amount, :status, :at, :at)
        """,
        {
            "container": container_id,
            "booking": booking_id,
            "kind": charge_kind.value,
            "tariff": tariff_id,
            "negotiated": customer_tariff_id,
            "start": start_on,
            "end": end_on,
            "elapsed": elapsed_days,
            "free": free_days,
            "billable": billable_days,
            "amount": amount_cents,
            "status": PeriodStatus.CLOSED.value,
            "at": utc_now(),
        },
    )


def get_period(conn: sqlite3.Connection, period_id: int) -> dict[str, Any]:
    """Fetch one period with the facts a billing clerk needs."""
    return fetch_one(
        conn,
        """
        SELECT p.*, c.number AS container_number, t.code AS type_code,
               b.code AS booking_code, cu.code AS customer_code, cu.id AS customer_id,
               k.code AS carrier_code
        FROM charge_periods p
        JOIN containers c ON c.id = p.container_id
        JOIN container_types t ON t.id = c.type_id
        JOIN bookings b ON b.id = p.booking_id
        JOIN customers cu ON cu.id = b.customer_id
        JOIN carriers k ON k.id = c.carrier_id
        WHERE p.id = :id
        """,
        {"id": period_id},
        entity="charge period",
        key=period_id,
    )


def find_period_for_clock(
    conn: sqlite3.Connection, *, container_id: int, charge_kind: ChargeKind, start_on: str
) -> dict[str, Any] | None:
    """A live period that already covers this container, kind and start date.

    A void period does not cover anything: voiding is how a desk retracts a
    charge, so the same clock may be computed again afterwards. The row stays -
    the retraction is a fact about the ledger - and computing again prices it
    afresh.
    """
    return find_one(
        conn,
        """
        SELECT * FROM charge_periods
        WHERE container_id = :container AND charge_kind = :kind AND start_on = :start
          AND status <> 'void'
        """,
        {"container": container_id, "kind": charge_kind.value, "start": start_on},
    )


def find_void_period_for_clock(
    conn: sqlite3.Connection, *, container_id: int, charge_kind: ChargeKind, start_on: str
) -> dict[str, Any] | None:
    """The retracted period that held this key, if a desk voided it."""
    return find_one(
        conn,
        """
        SELECT * FROM charge_periods
        WHERE container_id = :container AND charge_kind = :kind AND start_on = :start
          AND status = 'void'
        """,
        {"container": container_id, "kind": charge_kind.value, "start": start_on},
    )


def list_periods(
    conn: sqlite3.Connection,
    *,
    status: PeriodStatus | None = None,
    customer_code: str | None = None,
    booking_code: str | None = None,
    start_from: str | None = None,
    start_to: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Periods newest first, filtered by status, customer, booking or start window."""
    return fetch_all(
        conn,
        """
        SELECT p.*, c.number AS container_number, b.code AS booking_code,
               cu.code AS customer_code, t.code AS type_code, k.code AS carrier_code
        FROM charge_periods p
        JOIN containers c ON c.id = p.container_id
        JOIN bookings b ON b.id = p.booking_id
        JOIN customers cu ON cu.id = b.customer_id
        JOIN container_types t ON t.id = c.type_id
        JOIN carriers k ON k.id = c.carrier_id
        WHERE (:start_from IS NULL OR p.start_on >= :start_from)
          AND (:start_to IS NULL OR p.start_on <= :start_to)
          AND (:status IS NULL OR p.status = :status)
          AND (:customer IS NULL OR cu.code = :customer)
          AND (:booking IS NULL OR b.code = :booking)
        ORDER BY p.start_on DESC, p.id DESC
        LIMIT :limit
        """,
        {
            "start_from": start_from,
            "start_to": start_to,
            "status": None if status is None else status.value,
            "customer": None if customer_code is None else customer_code.strip().upper(),
            "booking": None if booking_code is None else booking_code.strip().upper(),
            "limit": limit,
        },
    )


def already_priced(
    conn: sqlite3.Connection, *, booking_id: int, charge_kind: str
) -> list[dict[str, Any]]:
    """Clocks of a booking that carry a figure already, with the invoice that bills each."""
    return [
        dict(row)
        for row in conn.execute(
            """SELECT p.id AS period_id, v.number AS invoice FROM charge_periods p
            LEFT JOIN invoice_lines l ON l.period_id = p.id
            LEFT JOIN invoices v ON v.id = l.invoice_id
            WHERE p.booking_id = :booking_id AND p.charge_kind = :charge_kind
              AND p.status IN ('closed', 'no_charge', 'invoiced')
            ORDER BY p.id""",
            {"booking_id": booking_id, "charge_kind": charge_kind},
        )
    ]


def set_period_status(conn: sqlite3.Connection, period_id: int, status: PeriodStatus) -> None:
    """Write a period status."""
    execute(
        conn,
        "UPDATE charge_periods SET status = :status WHERE id = :id",
        {"status": status.value, "id": period_id},
    )


def update_period_pricing(
    conn: sqlite3.Connection,
    *,
    period_id: int,
    tariff_id: int,
    customer_tariff_id: int | None,
    start_on: str,
    end_on: str,
    elapsed_days: int,
    free_days: int,
    billable_days: int,
    amount_cents: int,
    status: PeriodStatus,
) -> None:
    """Overwrite the priced facts of a period after a reprice."""
    remember_period(conn, period_id)
    execute(
        conn,
        """
        UPDATE charge_periods
        SET tariff_id = :tariff, customer_tariff_id = :negotiated,
            start_on = :start, end_on = :end, elapsed_days = :elapsed,
            free_days = :free, billable_days = :billable, amount_cents = :amount,
            status = :status, computed_at = :at
        WHERE id = :id
        """,
        {
            "tariff": tariff_id,
            "negotiated": customer_tariff_id,
            "start": start_on,
            "end": end_on,
            "elapsed": elapsed_days,
            "free": free_days,
            "billable": billable_days,
            "amount": amount_cents,
            "status": status.value,
            "at": utc_now(),
            "id": period_id,
        },
    )


def remember_period(conn: sqlite3.Connection, period_id: int) -> None:
    conn.execute(
        "INSERT INTO period_history SELECT *,? FROM charge_periods WHERE id=?",
        (utc_now(), period_id),
    )
