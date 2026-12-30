"""Onboarding the customer book from a spreadsheet.

A desk moving off a spreadsheet arrives with fifty shippers at once, and a
half-imported customer list is worse than none: the good rows land and every bad
row comes back with its line number and the code that refused it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from demurly.domain.csv_rows import ImportReport, open_reader, row_text
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database

CUSTOMER_COLUMNS = (
    "code",
    "name",
    "billing_email",
    "payment_terms_days",
    "discount_bp",
    "credit_limit",
    "vat_rate",
    "vat_number",
    "interest_rate",
    "interest_grace_days",
    "claim_window_days",
    "active",
)


def optional_bp(row: dict[str, Any], name: str) -> int:
    """A percentage column, or zero when the column is empty."""
    from demurly.domain.money import parse_basis_points

    raw = row_text(row, name)
    return parse_basis_points(raw, field=name) if raw else 0


def optional_int(row: dict[str, Any], name: str) -> int:
    """A whole-number column, or zero when the column is empty."""
    raw = row_text(row, name)
    return int(raw) if raw else 0


def import_customers(db: Database, *, actor: str, path: Path) -> ImportReport:
    """Onboard customers from a CSV, one savepoint per row.

    A desk moving off a spreadsheet arrives with fifty shippers at once, and a
    half-imported customer list is worse than none: the good rows land and every
    bad row comes back with its line number and the code that refused it.
    """
    from demurly.domain.money import parse_cents
    from demurly.domain.registry import register_customer, update_customer_terms

    handle, reader = open_reader(path, CUSTOMER_COLUMNS)
    report = ImportReport()
    try:
        with db.transaction():
            for number, row in enumerate(reader, start=2):
                try:
                    terms = row_text(row, "payment_terms_days")
                    discount = row_text(row, "discount_bp")
                    limit = row_text(row, "credit_limit")
                    register_customer(
                        db,
                        actor=actor,
                        code=row_text(row, "code"),
                        name=row_text(row, "name"),
                        billing_email=row_text(row, "billing_email") or None,
                        payment_terms_days=int(terms) if terms else 30,
                        discount_bp=int(discount) if discount else 0,
                        credit_limit_cents=parse_cents(limit, field="credit_limit") if limit else 0,
                        vat_bp=optional_bp(row, "vat_rate"),
                        vat_number=row_text(row, "vat_number"),
                        interest_bp=optional_bp(row, "interest_rate"),
                        interest_grace_days=optional_int(row, "interest_grace_days"),
                        claim_window_days=optional_int(row, "claim_window_days"),
                    )
                    if (row_text(row, "active") or "yes").lower() in {"no", "false", "0"}:
                        update_customer_terms(
                            db,
                            actor=actor,
                            code=row_text(row, "code"),
                            active=False,
                        )
                except DemurlyError as error:
                    report.rejected.append(
                        {"line": number, "code": error.code.code, "detail": error.detail}
                    )
                    continue
                except ValueError as error:
                    report.rejected.append(
                        {"line": number, "code": ErrorCode.INVALID_VALUE.code, "detail": str(error)}
                    )
                    continue
                report.accepted += 1
    finally:
        handle.close()
    return report
