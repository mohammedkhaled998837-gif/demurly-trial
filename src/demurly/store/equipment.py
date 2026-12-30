"""Container types, containers, bookings and the moves that drive the clocks."""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.domain.identifiers import (
    normalise_code,
    normalise_equipment_code,
    require_text,
)
from demurly.specs.enums import ContainerStatus
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.bookings import (
    add_booking_free_days,
    create_booking,
    free_days_adjustment,
    get_booking,
    get_booking_by_id,
    list_bookings,
    list_free_days,
    set_booking_status,
)
from demurly.store.db import utc_now
from demurly.store.query import execute, fetch_all, fetch_one, find_one


def create_container_type(
    conn: sqlite3.Connection, *, code: str, name: str, nominal_teu: int
) -> int:
    """Register an equipment type such as 40HC."""
    normalised = normalise_equipment_code(code, field="code")
    if find_one(conn, "SELECT id FROM container_types WHERE code = :code", {"code": normalised}):
        raise DemurlyError(
            ErrorCode.DUPLICATE, f"container type {normalised!r} exists", field="code"
        )
    if not 1 <= nominal_teu <= 4:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"nominal_teu must be between 1 and 4; got {nominal_teu}",
            field="nominal_teu",
        )
    return execute(
        conn,
        """
        INSERT INTO container_types (code, name, nominal_teu, created_at)
        VALUES (:code, :name, :teu, :at)
        """,
        {
            "code": normalised,
            "name": require_text(name, field="name"),
            "teu": nominal_teu,
            "at": utc_now(),
        },
    )


def get_container_type(conn: sqlite3.Connection, code: str) -> dict[str, Any]:
    """Fetch one container type by code."""
    normalised = normalise_equipment_code(code, field="code")
    return fetch_one(
        conn,
        "SELECT * FROM container_types WHERE code = :code",
        {"code": normalised},
        entity="container type",
        key=code,
    )


def get_container_type_by_id(conn: sqlite3.Connection, type_id: int) -> dict[str, Any]:
    """Fetch one container type by primary key."""
    return fetch_one(
        conn,
        "SELECT * FROM container_types WHERE id = :id",
        {"id": type_id},
        entity="container type",
        key=type_id,
    )


def list_container_types(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every container type in code order."""
    return fetch_all(conn, "SELECT * FROM container_types ORDER BY code")


def create_container(
    conn: sqlite3.Connection,
    *,
    number: str,
    type_id: int,
    carrier_id: int,
    status: ContainerStatus = ContainerStatus.IN_TRANSIT,
    owner_customer_id: int | None = None,
) -> int:
    """Register a container that has already passed ISO 6346 validation."""
    if find_one(conn, "SELECT id FROM containers WHERE number = :number", {"number": number}):
        raise DemurlyError(ErrorCode.DUPLICATE, f"container {number!r} exists", field="container")
    return execute(
        conn,
        """
        INSERT INTO containers (number, type_id, carrier_id, status, owner_customer_id, created_at)
        VALUES (:number, :type, :carrier, :status, :owner, :at)
        """,
        {
            "number": number,
            "type": type_id,
            "carrier": carrier_id,
            "status": status.value,
            "owner": owner_customer_id,
            "at": utc_now(),
        },
    )


def get_container(conn: sqlite3.Connection, number: str) -> dict[str, Any]:
    """Fetch one container with its type and carrier codes."""
    return fetch_one(
        conn,
        """
        SELECT c.*, t.code AS type_code, t.nominal_teu, k.code AS carrier_code
        FROM containers c
        JOIN container_types t ON t.id = c.type_id
        JOIN carriers k ON k.id = c.carrier_id
        WHERE c.number = :number
        """,
        {"number": number},
        entity="container",
        key=number,
    )


def get_container_by_id(conn: sqlite3.Connection, container_id: int) -> dict[str, Any]:
    """Fetch one container by primary key."""
    return fetch_one(
        conn,
        "SELECT * FROM containers WHERE id = :id",
        {"id": container_id},
        entity="container",
        key=container_id,
    )


def list_containers(
    conn: sqlite3.Connection,
    *,
    status: ContainerStatus | None = None,
    carrier_code: str | None = None,
) -> list[dict[str, Any]]:
    """Containers in number order, filtered by status and carrier."""
    return fetch_all(
        conn,
        """
        SELECT c.*, t.code AS type_code, k.code AS carrier_code,
               owner.code AS owner_code
        FROM containers c
        LEFT JOIN customers owner ON owner.id = c.owner_customer_id
        JOIN container_types t ON t.id = c.type_id
        JOIN carriers k ON k.id = c.carrier_id
        WHERE (:status IS NULL OR c.status = :status)
          AND (:carrier IS NULL OR k.code = :carrier)
        ORDER BY c.number
        """,
        {
            "status": None if status is None else status.value,
            "carrier": (
                None if carrier_code is None else normalise_code(carrier_code, field="carrier")
            ),
        },
    )


def set_container_status(
    conn: sqlite3.Connection, container_id: int, status: ContainerStatus
) -> None:
    """Write a container status."""
    execute(
        conn,
        "UPDATE containers SET status = :status WHERE id = :id",
        {"status": status.value, "id": container_id},
    )


__all__ = [
    "add_booking_free_days",
    "create_booking",
    "create_container",
    "create_container_type",
    "free_days_adjustment",
    "get_booking",
    "get_booking_by_id",
    "get_container",
    "get_container_by_id",
    "get_container_type",
    "get_container_type_by_id",
    "list_bookings",
    "list_container_types",
    "list_containers",
    "list_free_days",
    "set_booking_status",
    "set_container_status",
]
