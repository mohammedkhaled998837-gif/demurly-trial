"""Locations, their holiday calendars, carriers and customers."""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.domain.identifiers import normalise_code, require_text
from demurly.specs.enums import LocationKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.customers import (
    create_customer,
    get_customer,
    get_customer_by_id,
    list_customers,
    update_customer,
)
from demurly.store.db import utc_now
from demurly.store.query import duplicate_error, execute, fetch_all, fetch_one, find_one


def create_location(
    conn: sqlite3.Connection,
    *,
    code: str,
    name: str,
    kind: LocationKind,
    country_code: str | None = None,
) -> int:
    """Register a port, depot or warehouse."""
    normalised = normalise_code(code, field="code")
    if find_one(conn, "SELECT id FROM locations WHERE code = :code", {"code": normalised}):
        raise duplicate_error("location", "code", normalised)
    country = None if country_code is None else country_code.strip().upper()
    if country is not None and (len(country) != 2 or not country.isalpha()):
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"country_code must be two letters; got {country_code!r}",
            field="country_code",
        )
    return execute(
        conn,
        """
        INSERT INTO locations (code, name, kind, country_code, created_at)
        VALUES (:code, :name, :kind, :country, :at)
        """,
        {
            "code": normalised,
            "name": require_text(name, field="name"),
            "kind": kind.value,
            "country": country,
            "at": utc_now(),
        },
    )


def get_location(conn: sqlite3.Connection, code: str) -> dict[str, Any]:
    """Fetch one location by code."""
    normalised = normalise_code(code, field="code")
    return fetch_one(
        conn,
        "SELECT * FROM locations WHERE code = :code",
        {"code": normalised},
        entity="location",
        key=code,
    )


def get_location_by_id(conn: sqlite3.Connection, location_id: int) -> dict[str, Any]:
    """Fetch one location by primary key."""
    return fetch_one(
        conn,
        "SELECT * FROM locations WHERE id = :id",
        {"id": location_id},
        entity="location",
        key=location_id,
    )


def list_locations(
    conn: sqlite3.Connection, *, kind: LocationKind | None = None
) -> list[dict[str, Any]]:
    """Locations in code order, optionally of one kind."""
    if kind is None:
        return fetch_all(conn, "SELECT * FROM locations ORDER BY code")
    return fetch_all(
        conn, "SELECT * FROM locations WHERE kind = :kind ORDER BY code", {"kind": kind.value}
    )


def list_holidays(conn: sqlite3.Connection, location_id: int) -> list[dict[str, Any]]:
    """Holidays of one location in date order."""
    return fetch_all(
        conn,
        "SELECT day, name FROM holidays WHERE location_id = :id ORDER BY day",
        {"id": location_id},
    )


def create_carrier(conn: sqlite3.Connection, *, code: str, name: str) -> int:
    """Register a shipping line."""
    normalised = normalise_code(code, field="code")
    if find_one(conn, "SELECT id FROM carriers WHERE code = :code", {"code": normalised}):
        raise duplicate_error("carrier", "code", normalised)
    return execute(
        conn,
        "INSERT INTO carriers (code, name, created_at) VALUES (:code, :name, :at)",
        {"code": normalised, "name": require_text(name, field="name"), "at": utc_now()},
    )


def get_carrier(conn: sqlite3.Connection, code: str) -> dict[str, Any]:
    """Fetch one carrier by code."""
    normalised = normalise_code(code, field="code")
    return fetch_one(
        conn,
        "SELECT * FROM carriers WHERE code = :code",
        {"code": normalised},
        entity="carrier",
        key=code,
    )


def get_carrier_by_id(conn: sqlite3.Connection, carrier_id: int) -> dict[str, Any]:
    """Fetch one carrier by primary key."""
    return fetch_one(
        conn,
        "SELECT * FROM carriers WHERE id = :id",
        {"id": carrier_id},
        entity="carrier",
        key=carrier_id,
    )


def list_carriers(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every carrier, in code order."""
    return fetch_all(conn, "SELECT * FROM carriers ORDER BY code")


__all__ = [
    "create_carrier",
    "create_customer",
    "create_location",
    "get_carrier",
    "get_carrier_by_id",
    "get_customer",
    "get_customer_by_id",
    "get_location",
    "get_location_by_id",
    "list_carriers",
    "list_customers",
    "list_holidays",
    "list_locations",
    "update_customer",
]
