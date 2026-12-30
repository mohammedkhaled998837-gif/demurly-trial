"""Payment promises: a customer saying when the money will arrive, and what came of it."""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all, fetch_one


def insert_promise(
    conn: sqlite3.Connection,
    *,
    invoice_id: int,
    promised_on: str,
    amount_cents: int,
    note: str,
    created_by: str,
) -> int:
    """Record a promise against an invoice."""
    return execute(
        conn,
        """
        INSERT INTO payment_promises
            (invoice_id, promised_on, amount_cents, note, created_by, created_at)
        VALUES (:invoice_id, :promised_on, :amount_cents, :note, :created_by, :created_at)
        """,
        {
            "invoice_id": invoice_id,
            "promised_on": promised_on,
            "amount_cents": amount_cents,
            "note": note,
            "created_by": created_by,
            "created_at": utc_now(),
        },
    )


def get_promise(conn: sqlite3.Connection, promise_id: int) -> dict[str, Any]:
    """One promise with the invoice it is about."""
    return fetch_one(
        conn,
        """
        SELECT p.*, v.number AS invoice_number, cu.code AS customer_code
        FROM payment_promises p
        JOIN invoices v ON v.id = p.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE p.id = :id
        """,
        {"id": promise_id},
        entity="promise",
        key=promise_id,
    )


def list_promises(
    conn: sqlite3.Connection,
    *,
    open_only: bool = False,
    customer_code: str | None = None,
    promised_on_or_before: str | None = None,
    promised_on_or_after: str | None = None,
) -> list[dict[str, Any]]:
    """Promises soonest first, optionally only the ones still standing."""
    return fetch_all(
        conn,
        """
        SELECT p.*, v.number AS invoice_number, cu.code AS customer_code
        FROM payment_promises p
        JOIN invoices v ON v.id = p.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE (:open_only = 0 OR (p.kept_on IS NULL AND p.broken_on IS NULL))
          AND (:customer IS NULL OR cu.code = :customer)
          AND (:promised_by IS NULL OR p.promised_on <= :promised_by)
          AND (:promised_from IS NULL OR p.promised_on >= :promised_from)
        ORDER BY p.promised_on, p.id
        """,
        {
            "open_only": 1 if open_only else 0,
            "customer": customer_code,
            "promised_by": promised_on_or_before,
            "promised_from": promised_on_or_after,
        },
    )


def mark_kept(conn: sqlite3.Connection, *, promise_id: int, kept_on: str) -> None:
    """A promise the money arrived against."""
    execute(
        conn,
        "UPDATE payment_promises SET kept_on = :kept_on WHERE id = :id AND kept_on IS NULL "
        "AND broken_on IS NULL",
        {"kept_on": kept_on, "id": promise_id},
    )


def mark_broken(conn: sqlite3.Connection, *, promise_id: int, broken_on: str, reason: str) -> None:
    """A promise that came and went."""
    execute(
        conn,
        "UPDATE payment_promises SET broken_on = :broken_on, broken_reason = :reason "
        "WHERE id = :id AND kept_on IS NULL AND broken_on IS NULL",
        {"broken_on": broken_on, "reason": reason, "id": promise_id},
    )


__all__ = [
    "get_promise",
    "insert_promise",
    "list_promises",
    "mark_broken",
    "mark_kept",
]


def move_promised_on(
    conn: sqlite3.Connection, *, promise_id: int, promised_on: str, note: str
) -> None:
    """Move the day a promise was made for, keeping what was said before.

    Only a promise that is still open moves: one that was kept or broken has an
    answer already, and moving its date would rewrite when the customer said the
    money would come.
    """
    execute(
        conn,
        """
        UPDATE payment_promises
        SET promised_on = :promised_on,
            note = CASE WHEN :note = '' THEN note
                        WHEN note = '' THEN :note
                        ELSE note || ' | ' || :note END
        WHERE id = :id AND kept_on IS NULL AND broken_on IS NULL
        """,
        {"id": promise_id, "promised_on": promised_on, "note": note},
    )
