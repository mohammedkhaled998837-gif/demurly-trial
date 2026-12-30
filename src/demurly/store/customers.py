"""Customers: their terms, tariff link, claim window and VAT rate."""

from __future__ import annotations

import sqlite3
from typing import Any

from demurly.domain.identifiers import normalise_code, require_text
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.customer_fields import (
    _basis_points,
    _claim_window,
    _clean_email,
    _grace_days,
    _vat_number,
)
from demurly.store.db import utc_now
from demurly.store.query import duplicate_error, execute, fetch_all, fetch_one, find_one


def create_customer(
    conn: sqlite3.Connection,
    *,
    code: str,
    name: str,
    billing_email: str | None = None,
    payment_terms_days: int = 30,
    discount_bp: int = 0,
    credit_limit_cents: int = 0,
    claim_window_days: int = 0,
    vat_bp: int = 0,
    vat_number: str = "",
    interest_bp: int = 0,
    interest_grace_days: int = 0,
    segment: str = "",
) -> int:
    """Register the party that pays demurrage and detention."""
    normalised = normalise_code(code, field="code")
    if find_one(conn, "SELECT id FROM customers WHERE code = :code", {"code": normalised}):
        raise duplicate_error("customer", "code", normalised)
    if not 0 <= payment_terms_days <= 365:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"payment_terms_days must be between 0 and 365; got {payment_terms_days}",
            field="payment_terms_days",
        )
    if not 0 <= discount_bp <= 10_000:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"discount_bp must be between 0 and 10000; got {discount_bp}",
            field="discount_bp",
        )
    if credit_limit_cents < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"credit_limit_cents must not be negative; got {credit_limit_cents}",
            field="credit_limit_cents",
        )
    return execute(
        conn,
        """
        INSERT INTO customers
            (code, name, billing_email, payment_terms_days, discount_bp,
             credit_limit_cents, claim_window_days, vat_bp, vat_number, interest_bp,
             interest_grace_days, segment, active, created_at)
        VALUES (:code, :name, :email, :terms, :discount, :limit, :claim, :vat, :vat_number,
                :interest, :grace, :segment, 1, :at)
        """,
        {
            "code": normalised,
            "name": require_text(name, field="name"),
            "email": _clean_email(billing_email),
            "terms": payment_terms_days,
            "discount": discount_bp,
            "limit": credit_limit_cents,
            "claim": _claim_window(claim_window_days),
            "vat": _basis_points(vat_bp, "vat_bp"),
            "vat_number": _vat_number(vat_number),
            "interest": _basis_points(interest_bp, "interest_bp"),
            "grace": _grace_days(interest_grace_days),
            "segment": _segment(segment),
            "at": utc_now(),
        },
    )


def get_customer(conn: sqlite3.Connection, code: str) -> dict[str, Any]:
    """Fetch one customer by code."""
    normalised = normalise_code(code, field="code")
    return fetch_one(
        conn,
        "SELECT * FROM customers WHERE code = :code",
        {"code": normalised},
        entity="customer",
        key=code,
    )


def get_customer_by_id(conn: sqlite3.Connection, customer_id: int) -> dict[str, Any]:
    """Fetch one customer by primary key."""
    return fetch_one(
        conn,
        "SELECT * FROM customers WHERE id = :id",
        {"id": customer_id},
        entity="customer",
        key=customer_id,
    )


def list_customers(conn: sqlite3.Connection, *, active_only: bool = True) -> list[dict[str, Any]]:
    """Customers in code order, active ones by default."""
    if active_only:
        return fetch_all(conn, "SELECT * FROM customers WHERE active = 1 ORDER BY code")
    return fetch_all(conn, "SELECT * FROM customers ORDER BY code")


def update_customer(
    conn: sqlite3.Connection,
    customer_id: int,
    *,
    name: str | None,
    billing_email: str | None,
    payment_terms_days: int | None,
    discount_bp: int | None,
    credit_limit_cents: int | None,
    claim_window_days: int | None = None,
    vat_bp: int | None = None,
    vat_number: str | None = None,
    interest_bp: int | None = None,
    interest_grace_days: int | None = None,
    segment: str | None = None,
    active: bool | None,
) -> None:
    """Write the commercial terms of a customer; ``None`` leaves a field alone."""
    customer = get_customer_by_id(conn, customer_id)
    _check_ranges(payment_terms_days, discount_bp, credit_limit_cents)
    execute(
        conn,
        """
        UPDATE customers SET
            name = :name,
            billing_email = :email,
            payment_terms_days = :terms,
            discount_bp = :discount,
            credit_limit_cents = :limit,
            claim_window_days = :claim,
            vat_bp = :vat,
            vat_number = :vat_number,
            interest_bp = :interest,
            interest_grace_days = :grace,
            segment = :segment,
            active = :active
        WHERE id = :id
        """,
        _updated_terms(
            customer,
            customer_id=customer_id,
            name=name,
            billing_email=billing_email,
            payment_terms_days=payment_terms_days,
            discount_bp=discount_bp,
            credit_limit_cents=credit_limit_cents,
            claim_window_days=claim_window_days,
            vat_bp=vat_bp,
            vat_number=vat_number,
            interest_bp=interest_bp,
            interest_grace_days=interest_grace_days,
            segment=segment,
            active=active,
        ),
    )


def _segment(value: str) -> str:
    """A customer's segment, as a short label the desk groups by."""
    cleaned = require_text(value, field="segment", limit=40) if value.strip() else ""
    return cleaned.upper()


def _check_ranges(
    payment_terms_days: int | None, discount_bp: int | None, credit_limit_cents: int | None
) -> None:
    """Refuse terms the schema would refuse, naming the field."""
    if payment_terms_days is not None and not 0 <= payment_terms_days <= 365:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"payment_terms_days must be between 0 and 365; got {payment_terms_days}",
            field="payment_terms_days",
        )
    if discount_bp is not None and not 0 <= discount_bp <= 10_000:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"discount_bp must be between 0 and 10000; got {discount_bp}",
            field="discount_bp",
        )
    if credit_limit_cents is not None and credit_limit_cents < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            "credit_limit_cents must not be negative",
            field="credit_limit_cents",
        )


def _updated_terms(customer: dict[str, Any], customer_id: int, **given: Any) -> dict[str, Any]:
    """Each field as given, or as it already stands when the caller left it alone."""
    return {
        "name": require_text(given["name"], field="name")
        if given["name"] is not None
        else customer["name"],
        "email": _clean_email(given["billing_email"])
        if given["billing_email"] is not None
        else customer["billing_email"],
        "terms": given["payment_terms_days"]
        if given["payment_terms_days"] is not None
        else customer["payment_terms_days"],
        "discount": given["discount_bp"]
        if given["discount_bp"] is not None
        else customer["discount_bp"],
        "limit": given["credit_limit_cents"]
        if given["credit_limit_cents"] is not None
        else customer["credit_limit_cents"],
        "claim": _claim_window(given["claim_window_days"])
        if given["claim_window_days"] is not None
        else int(customer["claim_window_days"]),
        "vat": _basis_points(given["vat_bp"], "vat_bp")
        if given["vat_bp"] is not None
        else int(customer["vat_bp"]),
        "vat_number": _vat_number(given["vat_number"])
        if given["vat_number"] is not None
        else customer["vat_number"],
        "interest": _basis_points(given["interest_bp"], "interest_bp")
        if given["interest_bp"] is not None
        else int(customer["interest_bp"]),
        "grace": _grace_days(given["interest_grace_days"])
        if given["interest_grace_days"] is not None
        else int(customer["interest_grace_days"]),
        "segment": _segment(given["segment"])
        if given["segment"] is not None
        else str(customer["segment"]),
        "active": (1 if given["active"] else 0)
        if given["active"] is not None
        else customer["active"],
        "id": customer_id,
    }
