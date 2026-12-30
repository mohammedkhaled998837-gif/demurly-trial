"""Checking the fields a customer record carries before it is written.

A rate arrives as a string from the CLI and a window as a number; both have to be
inside what the schema allows, and the refusal names the field.
"""

from __future__ import annotations

from demurly.specs.errors import DemurlyError, ErrorCode


def _basis_points(value: int, field: str) -> int:
    """A rate in basis points: 14% VAT is 1400 basis points, 0 means none."""
    if not 0 <= value <= 10_000:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"{field} must be between 0 and 10000; got {value}",
            field=field,
        )
    return value


def _claim_window(days: int) -> int:
    """A claim window is a number of days a desk has to raise a charge, or zero."""
    if not 0 <= days <= 3650:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"claim_window_days must be between 0 and 3650; got {days}",
            field="claim_window_days",
        )
    return days


def _clean_email(raw: str | None) -> str | None:
    if raw is None or not raw.strip():
        return None
    text = raw.strip()
    if "@" not in text or any(character.isspace() for character in text):
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, f"billing_email is not an address: {raw!r}", field="email"
        )
    if len(text) > 200:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, "billing_email is longer than 200 characters", field="email"
        )
    return text


def _grace_days(days: int) -> int:
    """Days a customer has to pay before interest starts: 0 to 365."""
    if not 0 <= days <= 365:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"a grace period is 0 to 365 days; got {days}",
            field="interest_grace_days",
        )
    return days


def _vat_number(raw: str) -> str:
    """A tax registration number as the tax office prints it: upper case, no spaces."""
    cleaned = "".join(raw.split()).upper()
    if not cleaned:
        return ""
    if not 4 <= len(cleaned) <= 20 or not cleaned.isalnum():
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"a VAT number is 4 to 20 letters or digits; got {raw!r}",
            field="vat_number",
        )
    return cleaned
