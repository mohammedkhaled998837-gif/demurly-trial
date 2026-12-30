"""Tariffs, the charge periods computed from them, and disputes."""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.specs.enums import (
    ChargeKind,
    DayBasis,
)
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all, fetch_one, find_one


def create_tariff(
    conn: sqlite3.Connection,
    *,
    carrier_id: int,
    container_type_id: int,
    charge_kind: ChargeKind,
    free_days: int,
    day_basis: DayBasis,
    tiers_json: str,
) -> int:
    """Register the one tariff that covers a carrier, type and charge kind."""
    if free_days < 0 or free_days > 365:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"free_days must be between 0 and 365; got {free_days}",
            field="free_days",
        )
    if find_one(
        conn,
        """
        SELECT id FROM tariffs
        WHERE carrier_id = :carrier AND container_type_id = :type AND charge_kind = :kind
        """,
        {"carrier": carrier_id, "type": container_type_id, "kind": charge_kind.value},
    ):
        raise DemurlyError(
            ErrorCode.DUPLICATE,
            "a tariff already covers that carrier, container type and charge kind",
            field="tariff",
        )
    return execute(
        conn,
        """
        INSERT INTO tariffs
            (carrier_id, container_type_id, charge_kind, free_days, day_basis,
             tiers_json, active, created_at)
        VALUES (:carrier, :type, :kind, :free, :basis, :tiers, 1, :at)
        """,
        {
            "carrier": carrier_id,
            "type": container_type_id,
            "kind": charge_kind.value,
            "free": free_days,
            "basis": day_basis.value,
            "tiers": tiers_json,
            "at": utc_now(),
        },
    )


def get_tariff(conn: sqlite3.Connection, tariff_id: int) -> dict[str, Any]:
    """Fetch one tariff with carrier and type codes."""
    return fetch_one(
        conn,
        """
        SELECT t.*, k.code AS carrier_code, c.code AS type_code
        FROM tariffs t
        JOIN carriers k ON k.id = t.carrier_id
        JOIN container_types c ON c.id = t.container_type_id
        WHERE t.id = :id
        """,
        {"id": tariff_id},
        entity="tariff",
        key=tariff_id,
    )


def find_tariff(
    conn: sqlite3.Connection,
    *,
    carrier_id: int,
    container_type_id: int,
    charge_kind: ChargeKind,
) -> dict[str, Any] | None:
    """The active tariff for a carrier, type and charge kind."""
    return find_one(
        conn,
        """
        SELECT * FROM tariffs
        WHERE carrier_id = :carrier AND container_type_id = :type
          AND charge_kind = :kind AND active = 1
        """,
        {"carrier": carrier_id, "type": container_type_id, "kind": charge_kind.value},
    )


def list_tariffs(conn: sqlite3.Connection, *, active_only: bool = True) -> list[dict[str, Any]]:
    """Tariffs with their carrier and type codes."""
    return fetch_all(
        conn,
        """
        SELECT t.*, k.code AS carrier_code, c.code AS type_code
        FROM tariffs t
        JOIN carriers k ON k.id = t.carrier_id
        JOIN container_types c ON c.id = t.container_type_id
        WHERE (:active_only = 0 OR t.active = 1)
        ORDER BY k.code, c.code, t.charge_kind
        """,
        {"active_only": 1 if active_only else 0},
    )
