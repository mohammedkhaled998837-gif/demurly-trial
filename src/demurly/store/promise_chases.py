"""Chase attempts: every time somebody asked a customer where the money is."""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all


def insert_chase(
    conn: sqlite3.Connection,
    *,
    promise_id: int,
    chased_on: str,
    channel: str,
    note: str,
    next_on: str | None,
    created_by: str,
) -> int:
    """Record one chase against a promise."""
    return execute(
        conn,
        """
        INSERT INTO promise_chases
            (promise_id, chased_on, channel, note, next_on, created_by, created_at)
        VALUES
            (:promise_id, :chased_on, :channel, :note, :next_on, :created_by, :created_at)
        """,
        {
            "promise_id": promise_id,
            "chased_on": chased_on,
            "channel": channel,
            "note": note,
            "next_on": next_on,
            "created_by": created_by,
            "created_at": utc_now(),
        },
    )


def list_chases(
    conn: sqlite3.Connection,
    *,
    promise_id: int | None = None,
    customer_code: str | None = None,
    since: str | None = None,
) -> list[dict[str, Any]]:
    """Chases newest first, with the promise and invoice they belong to."""
    return fetch_all(
        conn,
        """
        SELECT c.*, p.promised_on AS promised_on, p.amount_cents AS amount_cents,
               v.number AS invoice_number, cu.code AS customer_code
        FROM promise_chases c
        JOIN payment_promises p ON p.id = c.promise_id
        JOIN invoices v ON v.id = p.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE (:promise_id IS NULL OR c.promise_id = :promise_id)
          AND (:customer IS NULL OR cu.code = :customer)
          AND (:since IS NULL OR c.chased_on >= :since)
        ORDER BY c.chased_on DESC, c.id DESC
        """,
        {"promise_id": promise_id, "customer": customer_code, "since": since},
    )


def last_chase_by_promise(conn: sqlite3.Connection) -> dict[int, str]:
    """The day each promise was last chased, for the summary and the CSV."""
    rows = fetch_all(
        conn,
        """
        SELECT promise_id, max(chased_on) AS chased_on
        FROM promise_chases
        GROUP BY promise_id
        """,
    )
    return {int(row["promise_id"]): str(row["chased_on"]) for row in rows}


__all__ = ["insert_chase", "last_chase_by_promise", "list_chases"]
