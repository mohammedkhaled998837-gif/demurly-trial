"""Human-facing identifiers: codes, business references and container numbers.

Codes are normalised once, at the edge, so the database never holds two spellings
of the same port. The alphabet is deliberately narrow: uppercase letters, digits
and single dashes, which survives CSV round-trips and shell quoting.
"""

from __future__ import annotations

import re

from demurly.specs.errors import DemurlyError, ErrorCode

_CODE_PATTERN = re.compile(r"^[A-Z][A-Z0-9]*(-[A-Z0-9]+)*$")
_MAX_CODE_LENGTH = 32


def normalise_code(raw: str, *, field: str) -> str:
    """Uppercase and validate a short organisational code."""
    text = raw.strip().upper()
    if not text:
        raise DemurlyError(ErrorCode.MISSING_FIELD, f"{field} is required", field=field)
    if len(text) > _MAX_CODE_LENGTH:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"{field} is longer than {_MAX_CODE_LENGTH} characters: {raw!r}",
            field=field,
        )
    if not _CODE_PATTERN.match(text):
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"{field} must be letters, digits and dashes, starting with a letter: {raw!r}",
            field=field,
        )
    return text


def normalise_equipment_code(raw: str, *, field: str) -> str:
    """Equipment type codes may start with a digit, as ISO size codes do (40HC)."""
    text = raw.strip().upper()
    if not text:
        raise DemurlyError(ErrorCode.MISSING_FIELD, f"{field} is required", field=field)
    if len(text) > 12:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"{field} is longer than 12 characters: {raw!r}",
            field=field,
        )
    if not re.match(r"^[A-Z0-9][A-Z0-9-]*$", text):
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"{field} must be letters, digits and dashes: {raw!r}",
            field=field,
        )
    return text


def require_text(raw: str, *, field: str, limit: int = 200) -> str:
    """Trimmed free text that must not be blank and must fit the column."""
    text = raw.strip()
    if not text:
        raise DemurlyError(ErrorCode.MISSING_FIELD, f"{field} is required", field=field)
    if len(text) > limit:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"{field} is longer than {limit} characters",
            field=field,
        )
    return text


def optional_text(raw: str | None, *, field: str, limit: int = 200) -> str | None:
    """Optional free text: blank becomes ``None``, anything else is trimmed."""
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    return require_text(text, field=field, limit=limit)


def normalise_reference(raw: str, *, field: str, limit: int = 40) -> str:
    """Business references keep their case but lose surrounding whitespace."""
    text = raw.strip()
    if not text:
        raise DemurlyError(ErrorCode.MISSING_FIELD, f"{field} is required", field=field)
    if len(text) > limit:
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, f"{field} is longer than {limit} characters", field=field
        )
    if any(character.isspace() for character in text):
        raise DemurlyError(
            ErrorCode.INVALID_VALUE, f"{field} must not contain spaces: {raw!r}", field=field
        )
    return text
