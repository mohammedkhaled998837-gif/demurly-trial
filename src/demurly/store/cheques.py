"""Cheques: the paper a customer hands over, and what became of it."""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all, fetch_one, find_one

HELD = "held"
CLEARED = "cleared"
BOUNCED = "bounced"
CANCELLED = "cancelled"


def insert_cheque(
    conn: sqlite3.Connection,
    *,
    customer_id: int,
    received_on: str,
    due_on: str,
    amount_cents: int,
    reference: str,
    bank: str,
    note: str,
    recorded_by: str,
) -> int:
    """Write a cheque into the register while it is still held."""
    return execute(
        conn,
        """
        INSERT INTO cheques (
            customer_id, received_on, due_on, amount_cents, reference, bank,
            status, note, recorded_by, created_at
        ) VALUES (
            :customer_id, :received_on, :due_on, :amount_cents, :reference, :bank,
            :status, :note, :recorded_by, :created_at
        )
        """,
        {
            "customer_id": customer_id,
            "received_on": received_on,
            "due_on": due_on,
            "amount_cents": amount_cents,
            "reference": reference,
            "bank": bank,
            "status": HELD,
            "note": note,
            "recorded_by": recorded_by,
            "created_at": utc_now(),
        },
    )


def get_cheque(conn: sqlite3.Connection, cheque_id: int) -> dict[str, Any]:
    """Fetch one cheque with the customer code the register prints."""
    return fetch_one(
        conn,
        """
        SELECT ch.*, cu.code AS customer_code, cu.name AS customer_name
        FROM cheques ch
        JOIN customers cu ON cu.id = ch.customer_id
        WHERE ch.id = :id
        """,
        {"id": cheque_id},
        entity="cheque",
        key=cheque_id,
    )


def find_by_reference(
    conn: sqlite3.Connection, *, customer_id: int, reference: str
) -> dict[str, Any] | None:
    """Look for a cheque the same customer already gave us under this number."""
    return find_one(
        conn,
        "SELECT * FROM cheques WHERE customer_id = :customer_id AND reference = :reference",
        {"customer_id": customer_id, "reference": reference},
    )


def list_cheques(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    customer_id: int | None = None,
) -> list[dict[str, Any]]:
    """Every cheque, soonest due first, optionally narrowed by status or customer."""
    sql = [
        """
        SELECT ch.*, cu.code AS customer_code, cu.name AS customer_name
        FROM cheques ch
        JOIN customers cu ON cu.id = ch.customer_id
        WHERE 1 = 1
        """
    ]
    params: dict[str, Any] = {}
    if status is not None:
        sql.append("AND ch.status = :status")
        params["status"] = status
    if customer_id is not None:
        sql.append("AND ch.customer_id = :customer_id")
        params["customer_id"] = customer_id
    sql.append("ORDER BY ch.due_on, ch.id")
    return fetch_all(conn, " ".join(sql), params)


def mark_replaced(conn: sqlite3.Connection, *, cheque_id: int, replaced_by: int) -> None:
    """Point a cheque at the one that took its place."""
    execute(
        conn,
        "UPDATE cheques SET replaced_by = :replaced_by WHERE id = :id",
        {"id": cheque_id, "replaced_by": replaced_by},
    )


def settle(
    conn: sqlite3.Connection,
    *,
    cheque_id: int,
    status: str,
    settled_on: str,
    note: str = "",
) -> None:
    """Stamp what became of a cheque and the day it happened."""
    earliest = conn.execute("SELECT received_on FROM cheques WHERE id=?", (cheque_id,)).fetchone()
    if earliest and settled_on < earliest[0]:
        from demurly.specs.errors import DemurlyError, ErrorCode

        raise DemurlyError(
            ErrorCode.INVALID_DATE,
            f"Cheque #{cheque_id} received {earliest[0]}. Use --on {earliest[0]} or later.",
            field="on",
        )
    execute(
        conn,
        """
        UPDATE cheques
        SET status = :status, settled_on = :settled_on,
            note = CASE WHEN :note = '' THEN note ELSE :note END
        WHERE id = :id
        """,
        {"id": cheque_id, "status": status, "settled_on": settled_on, "note": note},
    )


def return_cleared(
    conn: sqlite3.Connection, *, payment: dict[str, Any], returned_on: str, reason: str
) -> int | None:
    """Mark the cheque behind a reversed receipt as returned, and say which one it was.

    The day it cleared stays in the history, so the month it cleared in reads as before.
    """
    row = conn.execute(
        """SELECT id FROM cheques WHERE customer_id=? AND reference=? AND status=?
        AND settled_on=?""",
        (payment["customer_id"], payment["reference"], CLEARED, payment["received_on"]),
    ).fetchone()
    if row is None or payment["method"] != "cheque":
        return None
    conn.execute(
        "INSERT INTO cheque_history SELECT *,? FROM cheques WHERE id=?", (returned_on, row["id"])
    )
    settle(conn, cheque_id=row["id"], status=BOUNCED, settled_on=returned_on, note=reason)
    return int(row["id"])


def redeposit(conn: sqlite3.Connection, *, cheque_id: int, due_on: str, note: str) -> None:
    """Put a cheque back in the drawer on a new day, keeping what happened to it.

    A cheque that came back is often presented again once the customer has
    covered it. The register keeps the bounce in the note and returns the paper to
    the drawer, because the history is the reason the customer is on the watch
    list even after the money arrives.
    """
    execute(
        conn,
        """
        UPDATE cheques
        SET status = :status, settled_on = NULL, due_on = :due_on,
            note = CASE WHEN :note = '' THEN note ELSE note || ' | ' || :note END
        WHERE id = :id
        """,
        {"id": cheque_id, "status": HELD, "due_on": due_on, "note": note},
    )


def held_for_customer(conn: sqlite3.Connection, customer_id: int) -> list[dict[str, Any]]:
    """The cheques still in hand for one customer."""
    return fetch_all(
        conn,
        """
        SELECT * FROM cheques
        WHERE customer_id = :customer_id AND status = :status
        ORDER BY due_on, id
        """,
        {"customer_id": customer_id, "status": HELD},
    )


def held_totals(conn: sqlite3.Connection) -> dict[int, dict[str, Any]]:
    """How much each customer has in cheques still in the drawer.

    One query for the whole book: the exposure report walks every account, and a
    per-customer lookup would be one statement per row.
    """
    rows = fetch_all(
        conn,
        """
        SELECT customer_id, COUNT(*) AS cheques, SUM(amount_cents) AS amount_cents
        FROM cheques
        WHERE status = :status
        GROUP BY customer_id
        """,
        {"status": HELD},
    )
    return {
        int(row["customer_id"]): {
            "cheques": int(row["cheques"]),
            "amount_cents": int(row["amount_cents"] or 0),
        }
        for row in rows
    }


def settled_cheques(
    conn: sqlite3.Connection, *, status: str, since: str | None = None
) -> list[dict[str, Any]]:
    """The cheques that reached one end state, newest first.

    A bounced cheque is the one event a desk wants to count: a customer whose paper
    comes back twice is a customer whose paper stops being taken.
    """
    sql = [
        """
        SELECT ch.id, ch.reference, ch.bank, ch.amount_cents, ch.due_on, ch.settled_on,
               ch.note, ch.replaced_by, cu.code AS customer_code
        FROM (SELECT id,reference,bank,amount_cents,due_on,settled_on,note,
                     replaced_by,customer_id,status FROM cheques UNION ALL
              SELECT id,reference,bank,amount_cents,due_on,settled_on,note,
                     replaced_by,customer_id,status FROM cheque_history) ch
        JOIN customers cu ON cu.id = ch.customer_id
        WHERE ch.status = :status
        """
    ]
    params: dict[str, Any] = {"status": status}
    if since is not None:
        sql.append("AND ch.settled_on >= :since")
        params["since"] = since
    sql.append("ORDER BY ch.settled_on DESC, ch.id DESC")
    return fetch_all(conn, " ".join(sql), params)
