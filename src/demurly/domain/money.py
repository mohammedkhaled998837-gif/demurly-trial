"""Money is integer cents, everywhere, with no exceptions.

The ledger never stores a float and never stores a formatted string. Parsing is
exact: a value with a fraction of a cent is refused rather than rounded, because
rounding someone's money without asking is how invoices stop matching payments.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from demurly.domain.numeric import format_decimal, parse_decimal
from demurly.specs.errors import DemurlyError, ErrorCode

BASIS_POINTS_PER_UNIT = 10_000
CENTS_PER_UNIT = 100


def parse_cents(raw: str, *, field: str) -> int:
    """Parse a non-negative money amount into cents, refusing sub-cent precision."""
    value = parse_decimal(raw, field=field)
    if value < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"{field} must not be negative; got {format_decimal(value)}",
            field=field,
        )
    scaled = value * CENTS_PER_UNIT
    if scaled != scaled.to_integral_value():
        raise DemurlyError(
            ErrorCode.FRACTIONAL_CENTS,
            f"{field} has a fraction of a cent: {raw!r}",
            field=field,
        )
    return int(scaled)


def parse_signed_cents(raw: str, *, field: str) -> int:
    """Parse a money amount that may be negative, such as a credit line."""
    value = parse_decimal(raw, field=field)
    scaled = value * CENTS_PER_UNIT
    if scaled != scaled.to_integral_value():
        raise DemurlyError(
            ErrorCode.FRACTIONAL_CENTS,
            f"{field} has a fraction of a cent: {raw!r}",
            field=field,
        )
    return int(scaled)


def format_cents(cents: int) -> str:
    """Render cents as a plain two-place amount, e.g. ``-12.05``."""
    sign = "-" if cents < 0 else ""
    whole, part = divmod(abs(cents), CENTS_PER_UNIT)
    return f"{sign}{whole}.{part:02d}"


def apply_basis_points(cents: int, basis_points: int) -> int:
    """Scale an amount by basis points (100 bp = 1%), rounding halves up."""
    if basis_points < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"basis points must not be negative; got {basis_points}",
            field="basis_points",
        )
    scaled = Decimal(cents) * Decimal(basis_points) / Decimal(BASIS_POINTS_PER_UNIT)
    return int(scaled.to_integral_value(rounding="ROUND_HALF_UP"))


def parse_basis_points(raw: str, *, field: str) -> int:
    """Read a percentage a clerk typed, such as ``14`` or ``14.5``, as basis points."""
    text = raw.strip().rstrip("%").strip()
    if not text:
        raise DemurlyError(ErrorCode.MISSING_FIELD, f"{field} is empty", field=field)
    try:
        percent = Decimal(text)
    except InvalidOperation as exc:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, f"{field} is not a number: {raw!r}", field=field
        ) from exc
    if percent < 0:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, f"{field} must not be negative; got {raw!r}", field=field
        )
    scaled = percent * 100
    if scaled != scaled.to_integral_value():
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"{field} has more than two decimal places: {raw!r}",
            field=field,
        )
    return int(scaled)


def require_whole_cents(value: Decimal, *, field: str) -> int:
    """Convert a Decimal computed in the domain back to cents, refusing drift."""
    scaled = value * CENTS_PER_UNIT
    if scaled != scaled.to_integral_value():
        raise DemurlyError(
            ErrorCode.FRACTIONAL_CENTS,
            f"{field} resolves to a fraction of a cent: {format_decimal(value)}",
            field=field,
        )
    return int(scaled)


def cents_of(text: str) -> int:
    """Read a formatted amount back as integer cents, for a difference."""
    if text.startswith("-"):
        return -cents_of(text[1:])
    whole, _, part = text.partition(".")
    return int(whole) * 100 + int((part + "00")[:2])
