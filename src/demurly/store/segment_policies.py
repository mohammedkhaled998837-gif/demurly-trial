"""The terms a segment trades on, kept so a new customer starts from the right place."""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all, find_one


def upsert_policy(
    conn: sqlite3.Connection,
    *,
    segment: str,
    payment_terms_days: int,
    credit_limit_cents: int,
    claim_window_days: int,
    updated_by: str,
) -> None:
    """Write the terms a segment trades on, replacing what stood before."""
    execute(
        conn,
        """
        INSERT INTO segment_policies
            (segment, payment_terms_days, credit_limit_cents, claim_window_days,
             updated_by, updated_at)
        VALUES (:segment, :terms, :limit, :claim, :by, :at)
        ON CONFLICT(segment) DO UPDATE SET
            payment_terms_days = excluded.payment_terms_days,
            credit_limit_cents = excluded.credit_limit_cents,
            claim_window_days = excluded.claim_window_days,
            updated_by = excluded.updated_by,
            updated_at = excluded.updated_at
        """,
        {
            "segment": segment,
            "terms": payment_terms_days,
            "limit": credit_limit_cents,
            "claim": claim_window_days,
            "by": updated_by,
            "at": utc_now(),
        },
    )


def get_policy(conn: sqlite3.Connection, segment: str) -> dict[str, Any] | None:
    """The policy for one segment, or nothing when the segment trades on the default."""
    return find_one(
        conn,
        "SELECT * FROM segment_policies WHERE segment = :segment",
        {"segment": segment},
    )


def list_policies(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every segment policy, in segment order."""
    return fetch_all(conn, "SELECT * FROM segment_policies ORDER BY segment")


def delete_policy(conn: sqlite3.Connection, segment: str) -> None:
    """Drop a segment's policy, so its customers go back to the desk default."""
    execute(
        conn,
        "DELETE FROM segment_policies WHERE segment = :segment",
        {"segment": segment},
    )


__all__ = ["delete_policy", "get_policy", "list_policies", "upsert_policy"]
