"""Disputes: a contested period, who opened it and who decided it."""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.domain.dates import event_date, format_date, parse_date
from demurly.specs.enums import DisputeStatus
from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all, fetch_one, find_one


def insert_dispute(
    conn: sqlite3.Connection,
    *,
    period_id: int,
    opened_on: str,
    opened_by: str,
    reason: str,
    respond_by: str | None = None,
) -> int:
    """Open a dispute against a period."""
    return execute(
        conn,
        """
        INSERT INTO disputes (period_id, opened_on, opened_by, reason, status,
                              waiver_cents, decided_on, decided_by, note, created_at,
                              respond_by)
        VALUES (:period, :opened, :by, :reason, :status, 0, NULL, NULL, '', :at,
                :respond_by)
        """,
        {
            "period": period_id,
            "opened": format_date(parse_date(opened_on, field="opened_on")),
            "by": opened_by,
            "reason": reason,
            "status": DisputeStatus.OPEN.value,
            "respond_by": respond_by,
            "at": utc_now(),
        },
    )


def get_dispute(conn: sqlite3.Connection, dispute_id: int) -> dict[str, Any]:
    """Fetch one dispute with its period facts."""
    return fetch_one(
        conn,
        """
        SELECT d.*, p.amount_cents, p.container_id, p.charge_kind, p.billable_days,
               c.number AS container_number
        FROM disputes d
        JOIN charge_periods p ON p.id = d.period_id
        JOIN containers c ON c.id = p.container_id
        WHERE d.id = :id
        """,
        {"id": dispute_id},
        entity="dispute",
        key=dispute_id,
    )


def list_disputes(
    conn: sqlite3.Connection,
    *,
    status: DisputeStatus | None = None,
    customer_code: str | None = None,
    opened_on_or_before: str | None = None,
    opened_on_or_after: str | None = None,
) -> list[dict[str, Any]]:
    """Disputes newest first, optionally of one status, customer or opening cut-off."""
    return fetch_all(
        conn,
        """
        SELECT d.*, p.amount_cents, c.number AS container_number, p.charge_kind,
               ca.code AS carrier_code,
               p.status AS period_status, cu.code AS customer_code
        FROM disputes d
        JOIN charge_periods p ON p.id = d.period_id
        JOIN containers c ON c.id = p.container_id
        JOIN bookings b ON b.id = p.booking_id
        JOIN carriers ca ON ca.id = b.carrier_id
        JOIN customers cu ON cu.id = b.customer_id
        WHERE (:status IS NULL OR d.status = :status)
          AND (:customer IS NULL OR cu.code = :customer)
          AND (:opened_before IS NULL OR d.opened_on <= :opened_before)
          AND (:opened_after IS NULL OR d.opened_on >= :opened_after)
        ORDER BY d.opened_on DESC, d.id DESC
        """,
        {
            "status": None if status is None else status.value,
            "customer": customer_code,
            "opened_before": opened_on_or_before,
            "opened_after": opened_on_or_after,
        },
    )


def set_respond_by(conn: sqlite3.Connection, *, dispute_id: int, respond_by: str | None) -> None:
    """Move a dispute's promised decision date."""
    execute(
        conn,
        """
        UPDATE disputes
        SET respond_by = :respond_by
        WHERE id = :id AND status = 'open'
        """,
        {"respond_by": respond_by, "id": dispute_id},
    )


def reopen(conn: sqlite3.Connection, *, dispute_id: int, note: str) -> None:
    """Put a withdrawn dispute back in the queue, clearing the decision it had.

    Only a withdrawal is reopened: an upheld or rejected dispute was decided on
    its merits, and reopening one of those would let a second decision overwrite
    the first without the first disappearing from the record.
    """
    execute(
        conn,
        """
        UPDATE disputes
        SET status = 'open', decided_on = NULL, decided_by = NULL, waiver_cents = 0,
            note = CASE WHEN :note = '' THEN note ELSE note || ' | ' || :note END
        WHERE id = :id AND status = 'withdrawn'
        """,
        {"id": dispute_id, "note": note},
    )


def decide_dispute(
    conn: sqlite3.Connection,
    *,
    dispute_id: int,
    status: DisputeStatus,
    waiver_cents: int,
    decided_on: str,
    decided_by: str,
    note: str,
) -> None:
    """Record a dispute decision."""
    execute(
        conn,
        """
        UPDATE disputes
        SET status = :status, waiver_cents = :waiver, decided_on = :decided,
            decided_by = :by, note = :note
        WHERE id = :id
        """,
        {
            "status": status.value,
            "waiver": waiver_cents,
            "decided": format_date(event_date(decided_on, field="decided_on")),
            "by": decided_by,
            "note": note,
            "id": dispute_id,
        },
    )


def open_dispute_for_period(conn: sqlite3.Connection, period_id: int) -> dict[str, Any] | None:
    """The still-open dispute on a period, if any."""
    return find_one(
        conn,
        "SELECT * FROM disputes WHERE period_id = :id AND status = 'open' LIMIT 1",
        {"id": period_id},
    )


def waived_cents_for_period(conn: sqlite3.Connection, period_id: int) -> int:
    """The waiver granted on a period by an upheld dispute."""
    row = conn.execute(
        """
        SELECT COALESCE(SUM(waiver_cents), 0) AS waived FROM disputes
        WHERE period_id = :id AND status = 'upheld'
        """,
        {"id": period_id},
    ).fetchone()
    return int(row["waived"]) if row is not None else 0
