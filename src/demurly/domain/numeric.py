"""Exact decimal handling shared by readings, tolerances and uncertainty budgets.

Floats never touch a stored value. Everything is parsed into ``Decimal`` with a
bounded number of fractional places, because a resolution of 0.0000001 and a
typo of 0.00000001 must not become the same number.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from demurly.specs.errors import DemurlyError, ErrorCode

MAX_FRACTIONAL_PLACES = 6
MAX_INTEGER_DIGITS = 15
_REJECTED_TOKENS = frozenset({"nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"})


def parse_decimal(raw: str, *, field: str) -> Decimal:
    """Parse one decimal value or refuse with the field name in the message."""
    text = raw.strip()
    if not text:
        raise DemurlyError(ErrorCode.MISSING_FIELD, f"{field} is required", field=field)
    if text.lower() in _REJECTED_TOKENS:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"{field} must be a finite decimal; got {raw!r}",
            field=field,
        )
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"{field} must be a decimal number; got {raw!r}",
            field=field,
        ) from exc
    if not value.is_finite():
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"{field} must be a finite decimal; got {raw!r}",
            field=field,
        )
    exponent = value.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -MAX_FRACTIONAL_PLACES:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"{field} carries more than {MAX_FRACTIONAL_PLACES} decimal places: {raw!r}",
            field=field,
        )
    if value != 0 and value.adjusted() >= MAX_INTEGER_DIGITS:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"{field} is larger than the ledger accepts: {raw!r}",
            field=field,
        )
    return value


def format_decimal(value: Decimal) -> str:
    """Canonical plain-notation text, without an exponent and without trailing zeros."""
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text in {"", "-0"}:
        return "0"
    return text


def round_half_up(value: Decimal) -> int:
    """Round to the nearest integer, halves away from zero, as invoices expect."""
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def require_positive(value: Decimal, *, field: str) -> Decimal:
    """Refuse zero or negative values where the domain needs a magnitude."""
    if value <= 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"{field} must be greater than zero; got {format_decimal(value)}",
            field=field,
        )
    return value


def require_non_negative(value: Decimal, *, field: str) -> Decimal:
    """Refuse negative values where only a magnitude makes sense."""
    if value < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"{field} must not be negative; got {format_decimal(value)}",
            field=field,
        )
    return value
