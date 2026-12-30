"""Instalment plans: an overdue invoice split into dated parts a customer can meet."""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all, fetch_one, find_one


def insert_plan(
    conn: sqlite3.Connection,
    *,
    invoice_id: int,
    created_on: str,
    created_by: str,
    note: str,
) -> int:
    """Open a plan against an invoice."""
    return execute(
        conn,
        """
        INSERT INTO instalment_plans (invoice_id, created_on, created_by, note, created_at)
        VALUES (:invoice_id, :created_on, :created_by, :note, :created_at)
        """,
        {
            "invoice_id": invoice_id,
            "created_on": created_on,
            "created_by": created_by,
            "note": note,
            "created_at": utc_now(),
        },
    )


def insert_instalment(
    conn: sqlite3.Connection, *, plan_id: int, due_on: str, amount_cents: int
) -> int:
    """Add one dated part to a plan."""
    return execute(
        conn,
        """
        INSERT INTO instalments (plan_id, due_on, amount_cents)
        VALUES (:plan_id, :due_on, :amount_cents)
        """,
        {"plan_id": plan_id, "due_on": due_on, "amount_cents": amount_cents},
    )


def get_plan(conn: sqlite3.Connection, plan_id: int) -> dict[str, Any]:
    """One plan with the invoice and customer it is about."""
    return fetch_one(
        conn,
        """
        SELECT p.*, v.number AS invoice_number, cu.code AS customer_code
        FROM instalment_plans p
        JOIN invoices v ON v.id = p.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE p.id = :id
        """,
        {"id": plan_id},
        entity="instalment plan",
        key=plan_id,
    )


def open_plan_for_invoice(conn: sqlite3.Connection, invoice_id: int) -> dict[str, Any] | None:
    """The plan standing against an invoice, if there is one."""
    return find_one(
        conn,
        """
        SELECT * FROM instalment_plans
        WHERE invoice_id = :invoice_id AND cancelled_on IS NULL
        """,
        {"invoice_id": invoice_id},
    )


def list_plans(conn: sqlite3.Connection, *, open_only: bool = True) -> list[dict[str, Any]]:
    """Plans newest first, with the invoice and customer they are about."""
    return fetch_all(
        conn,
        """
        SELECT p.*, v.number AS invoice_number, cu.code AS customer_code
        FROM instalment_plans p
        JOIN invoices v ON v.id = p.invoice_id
        JOIN customers cu ON cu.id = v.customer_id
        WHERE (:open_only = 0 OR p.cancelled_on IS NULL)
        ORDER BY p.created_on DESC, p.id DESC
        """,
        {"open_only": 1 if open_only else 0},
    )


def instalments_for(conn: sqlite3.Connection, plan_id: int) -> list[dict[str, Any]]:
    """The dated parts of one plan, earliest first."""
    return fetch_all(
        conn,
        """
        SELECT * FROM instalments WHERE plan_id = :plan_id ORDER BY due_on, id
        """,
        {"plan_id": plan_id},
    )


def settle(conn: sqlite3.Connection, *, instalment_id: int, settled_on: str) -> None:
    """Mark one part as paid."""
    execute(
        conn,
        "UPDATE instalments SET settled_on = :settled_on WHERE id = :id AND settled_on IS NULL",
        {"settled_on": settled_on, "id": instalment_id},
    )


def shift_open_parts(conn: sqlite3.Connection, *, plan_id: int, days: int) -> int:
    """Move every unsettled part of a plan by a number of days, and say how many.

    A part that is already paid keeps the day it was paid on: the record of what
    happened is not the schedule, and moving a settled part would rewrite it.
    """
    cursor = conn.execute(
        """
        UPDATE instalments
        SET due_on = date(due_on, :offset)
        WHERE plan_id = :plan_id AND settled_on IS NULL
        """,
        {"offset": f"{days:+d} days", "plan_id": plan_id},
    )
    return int(cursor.rowcount or 0)


def note(conn: sqlite3.Connection, *, plan_id: int, note: str) -> None:
    """Append what happened to the note the plan carries, keeping what was there."""
    execute(
        conn,
        """
        UPDATE instalment_plans
        SET note = CASE WHEN note = '' THEN :note ELSE note || ' | ' || :note END
        WHERE id = :id
        """,
        {"note": note, "id": plan_id},
    )


def cancel(conn: sqlite3.Connection, *, plan_id: int, cancelled_on: str, reason: str) -> None:
    """Cancel a plan, keeping the day and the reason on the record."""
    execute(
        conn,
        """
        UPDATE instalment_plans
        SET cancelled_on = :cancelled_on, cancel_reason = :reason
        WHERE id = :id AND cancelled_on IS NULL
        """,
        {"cancelled_on": cancelled_on, "reason": reason, "id": plan_id},
    )


def get_instalment(conn: sqlite3.Connection, instalment_id: int) -> dict[str, Any]:
    """One dated part, with the plan it belongs to."""
    return fetch_one(
        conn,
        """
        SELECT i.*, p.invoice_id AS invoice_id FROM instalments i
        JOIN instalment_plans p ON p.id = i.plan_id
        WHERE i.id = :id
        """,
        {"id": instalment_id},
        entity="instalment",
        key=instalment_id,
    )


__all__ = [
    "cancel",
    "get_instalment",
    "get_plan",
    "insert_instalment",
    "insert_plan",
    "instalments_for",
    "list_plans",
    "open_plan_for_invoice",
    "settle",
]


def plan_status_by_invoice(conn: sqlite3.Connection, *, as_of: str) -> dict[str, dict[str, Any]]:
    """The open plan each invoice is on, and whether a part of it has slipped.

    One query rather than a lookup per invoice: the dunning run walks the whole
    overdue book, and a plan check per invoice would be one statement per row.
    """
    rows = fetch_all(
        conn,
        """
        SELECT p.id AS plan_id, p.invoice_id, i2.number AS invoice_number, p.created_on,
               MIN(CASE WHEN i.settled_on IS NULL THEN i.due_on END) AS next_due,
               SUM(
                   CASE WHEN i.settled_on IS NULL AND i.due_on < :as_of
                        THEN i.amount_cents ELSE 0 END
               ) AS slipped_cents
        FROM instalment_plans p
        JOIN instalments i ON i.plan_id = p.id
        JOIN invoices i2 ON i2.id = p.invoice_id
        WHERE p.cancelled_on IS NULL
        GROUP BY p.id, p.invoice_id, i2.number, p.created_on
        """,
        {"as_of": as_of},
    )
    return {
        str(row["invoice_number"]): {
            "plan_id": int(row["plan_id"]),
            "invoice_id": int(row["invoice_id"]),
            "created_on": row["created_on"],
            "next_due": row["next_due"],
            "slipped_cents": int(row["slipped_cents"] or 0),
        }
        for row in rows
    }


def cancelled_plans(conn: sqlite3.Connection, *, since: str | None = None) -> list[dict[str, Any]]:
    """The plans that were cancelled, with the day and the reason recorded."""
    sql = [
        """
        SELECT p.id AS plan_id, p.cancelled_on, p.cancel_reason, p.created_on,
               i2.number AS invoice_number, cu.code AS customer_code,
               (SELECT SUM(i.amount_cents) FROM instalments i
                 WHERE i.plan_id = p.id) AS total_cents,
               (SELECT SUM(i.amount_cents) FROM instalments i
                 WHERE i.plan_id = p.id AND i.settled_on IS NOT NULL) AS paid_cents
        FROM instalment_plans p
        JOIN invoices i2 ON i2.id = p.invoice_id
        JOIN customers cu ON cu.id = i2.customer_id
        WHERE p.cancelled_on IS NOT NULL
        """
    ]
    params: dict[str, Any] = {}
    if since is not None:
        sql.append("AND p.cancelled_on >= :since")
        params["since"] = since
    sql.append("ORDER BY p.cancelled_on DESC, p.id DESC")
    return fetch_all(conn, " ".join(sql), params)


def scheduled_totals(conn: sqlite3.Connection) -> dict[int, dict[str, Any]]:
    """How much each customer still has scheduled in parts, for the whole book.

    The exposure report walks every account, so it needs one query rather than a
    lookup per row.
    """
    rows = fetch_all(
        conn,
        """
        SELECT v.customer_id AS customer_id,
               COUNT(*) AS parts,
               SUM(i.amount_cents) AS amount_cents
        FROM instalments i
        JOIN instalment_plans p ON p.id = i.plan_id
        JOIN invoices v ON v.id = p.invoice_id
        WHERE p.cancelled_on IS NULL AND i.settled_on IS NULL
        GROUP BY v.customer_id
        """,
        {},
    )
    return {
        int(row["customer_id"]): {
            "parts": int(row["parts"]),
            "amount_cents": int(row["amount_cents"] or 0),
        }
        for row in rows
    }


def open_parts_for_customer(conn: sqlite3.Connection, customer_id: int) -> list[dict[str, Any]]:
    """Every unsettled part of every open plan a customer has, earliest first.

    The payment path asks this after the money is recorded: a part that was paid
    but never stamped is the same failure as a cheque that cleared without the
    ledger, only quieter.
    """
    return fetch_all(
        conn,
        """
        SELECT i.id, i.plan_id, i.due_on, i.amount_cents
        FROM instalments i
        JOIN instalment_plans p ON p.id = i.plan_id
        JOIN invoices v ON v.id = p.invoice_id
        WHERE v.customer_id = :customer_id
          AND p.cancelled_on IS NULL
          AND i.settled_on IS NULL
        ORDER BY i.due_on, i.id
        """,
        {"customer_id": customer_id},
    )
