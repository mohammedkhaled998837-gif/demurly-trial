"""The tariffs agreed with one customer, beside the carrier's own table.

A customer rate overrides the published table for that customer alone, and it is
stored apart so neither table can be read as the other.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.specs.enums import ChargeKind, DayBasis
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all, fetch_one, find_one


def create_customer_tariff(
    conn: sqlite3.Connection,
    *,
    customer_id: int,
    container_type_id: int,
    charge_kind: ChargeKind,
    free_days: int,
    day_basis: DayBasis,
    tiers_json: str,
) -> int:
    """Register the negotiated terms one customer has for one container type."""
    if free_days < 0 or free_days > 365:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"free_days must be between 0 and 365; got {free_days}",
            field="free_days",
        )
    if find_one(
        conn,
        """
        SELECT id FROM customer_tariffs
        WHERE customer_id = :customer AND container_type_id = :type
          AND charge_kind = :kind
        """,
        {"customer": customer_id, "type": container_type_id, "kind": charge_kind.value},
    ):
        raise DemurlyError(
            ErrorCode.DUPLICATE,
            "a negotiated tariff already covers that customer, container type and charge kind",
            field="tariff",
        )
    return execute(
        conn,
        """
        INSERT INTO customer_tariffs
            (customer_id, container_type_id, charge_kind, free_days, day_basis,
             tiers_json, active, created_at)
        VALUES (:customer, :type, :kind, :free, :basis, :tiers, 1, :at)
        """,
        {
            "customer": customer_id,
            "type": container_type_id,
            "kind": charge_kind.value,
            "free": free_days,
            "basis": day_basis.value,
            "tiers": tiers_json,
            "at": utc_now(),
        },
    )


def find_customer_tariff(
    conn: sqlite3.Connection,
    *,
    customer_id: int,
    container_type_id: int,
    charge_kind: ChargeKind,
    active_only: bool = True,
) -> dict[str, Any] | None:
    """The negotiated tariff for a customer, type and charge kind, if any.

    Pricing asks for an active one; renegotiating asks for the row whether or not
    it is active, because renegotiating a retired agreement reinstates it.
    """
    return find_one(
        conn,
        """
        SELECT * FROM customer_tariffs
        WHERE customer_id = :customer AND container_type_id = :type
          AND charge_kind = :kind AND (:active_only = 0 OR active = 1)
        """,
        {
            "customer": customer_id,
            "type": container_type_id,
            "kind": charge_kind.value,
            "active_only": 1 if active_only else 0,
        },
    )


def get_customer_tariff(conn: sqlite3.Connection, tariff_id: int) -> dict[str, Any]:
    """Fetch one negotiated tariff with its customer and type codes."""
    return fetch_one(
        conn,
        """
        SELECT n.*, cu.code AS customer_code, c.code AS type_code
        FROM customer_tariffs n
        JOIN customers cu ON cu.id = n.customer_id
        JOIN container_types c ON c.id = n.container_type_id
        WHERE n.id = :id
        """,
        {"id": tariff_id},
        entity="customer tariff",
        key=tariff_id,
    )


def list_customer_tariffs(
    conn: sqlite3.Connection, *, active_only: bool = True
) -> list[dict[str, Any]]:
    """Negotiated tariffs with their customer and type codes."""
    return fetch_all(
        conn,
        """
        SELECT n.*, cu.code AS customer_code, c.code AS type_code
        FROM customer_tariffs n
        JOIN customers cu ON cu.id = n.customer_id
        JOIN container_types c ON c.id = n.container_type_id
        WHERE (:active_only = 0 OR n.active = 1)
        ORDER BY cu.code, c.code, n.charge_kind
        """,
        {"active_only": 1 if active_only else 0},
    )


def set_customer_tariff_active(conn: sqlite3.Connection, *, tariff_id: int, active: bool) -> None:
    """Retire or reinstate a negotiated tariff without deleting its history."""
    execute(
        conn,
        "UPDATE customer_tariffs SET active = :active WHERE id = :id",
        {"active": 1 if active else 0, "id": tariff_id},
    )
