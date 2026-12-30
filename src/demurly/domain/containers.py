"""ISO 6346 container numbers: structure and check digit.

A container number is four letters and seven digits. The fourth letter marks the
equipment category (U for freight, J for detachable, Z for chassis), and the
seventh digit is a check digit computed from the first ten characters with a
weighted sum modulo eleven. Importing a number with a bad check digit is how a
typo becomes a phantom container on a demurrage invoice, so the check runs on
every path that accepts a number.
"""

from __future__ import annotations

from demurly.specs.errors import DemurlyError, ErrorCode

_LETTER_VALUES = {
    "A": 10,
    "B": 12,
    "C": 13,
    "D": 14,
    "E": 15,
    "F": 16,
    "G": 17,
    "H": 18,
    "I": 19,
    "J": 20,
    "K": 21,
    "L": 23,
    "M": 24,
    "N": 25,
    "O": 26,
    "P": 27,
    "Q": 28,
    "R": 29,
    "S": 30,
    "T": 31,
    "U": 32,
    "V": 34,
    "W": 35,
    "X": 36,
    "Y": 37,
    "Z": 38,
}
CATEGORY_LETTERS = frozenset({"U", "J", "Z"})
NUMBER_LENGTH = 11
CHECK_MODULUS = 11


def normalise_container_number(raw: str) -> str:
    """Uppercase, strip separators, validate structure and the ISO 6346 check digit."""
    text = raw.strip().upper().replace(" ", "").replace("-", "")
    if len(text) != NUMBER_LENGTH:
        raise DemurlyError(
            ErrorCode.INVALID_CONTAINER_NUMBER,
            f"a container number has 11 characters; got {raw!r}",
            field="container",
        )
    owner, category, serial, check = text[:3], text[3], text[4:10], text[10]
    if not owner.isalpha() or not owner.isascii():
        raise DemurlyError(
            ErrorCode.INVALID_CONTAINER_NUMBER,
            f"the owner code must be three letters; got {raw!r}",
            field="container",
        )
    if category not in CATEGORY_LETTERS:
        raise DemurlyError(
            ErrorCode.INVALID_CONTAINER_NUMBER,
            f"the category letter must be U, J or Z; got {category!r}",
            field="container",
        )
    if not serial.isdigit() or not check.isdigit():
        raise DemurlyError(
            ErrorCode.INVALID_CONTAINER_NUMBER,
            f"the serial and check digit must be numeric; got {raw!r}",
            field="container",
        )
    expected = check_digit(text[:10])
    if int(check) != expected:
        raise DemurlyError(
            ErrorCode.INVALID_CONTAINER_NUMBER,
            f"check digit for {text[:10]} is {expected}, not {check}",
            field="container",
        )
    return text


def check_digit(first_ten: str) -> int:
    """The ISO 6346 check digit for the first ten characters of a number."""
    if len(first_ten) != 10:
        raise ValueError("the check digit is computed over exactly ten characters")
    total = 0
    for position, character in enumerate(first_ten):
        if character.isdigit():
            value = int(character)
        elif character in _LETTER_VALUES:
            value = _LETTER_VALUES[character]
        else:
            raise DemurlyError(
                ErrorCode.INVALID_CONTAINER_NUMBER,
                f"{character!r} is not allowed in a container number",
                field="container",
            )
        total += value * (2**position)
    remainder = total % CHECK_MODULUS
    return 0 if remainder == CHECK_MODULUS - 1 else remainder


def is_valid(raw: str) -> bool:
    """True when the number parses and its check digit agrees."""
    try:
        normalise_container_number(raw)
    except DemurlyError:
        return False
    return True
