"""Closed vocabularies. Every token that reaches the database comes from here.

Parsing is strict: an unknown token is a refusal, never a silent default. That
is what keeps a typo in an import file from closing a container's clock on the
wrong day.
"""

from __future__ import annotations

from enum import Enum
from typing import TypeVar

from demurly.specs.errors import DemurlyError, ErrorCode

_TokenT = TypeVar("_TokenT", bound="TokenEnum")


class TokenEnum(str, Enum):
    """String enum that refuses unknown tokens with a stable error code."""

    @classmethod
    def parse(cls: type[_TokenT], raw: str, *, field: str) -> _TokenT:
        """Return the member whose value equals ``raw`` or refuse."""
        candidate = raw.strip()
        for member in cls:
            if member.value == candidate:
                return member
        accepted = ", ".join(member.value for member in cls)
        raise DemurlyError(
            ErrorCode.UNKNOWN_TOKEN,
            f"{field} must be one of: {accepted}; got {raw!r}",
            field=field,
        )

    def __str__(self) -> str:
        return str(self.value)


class LocationKind(TokenEnum):
    """What kind of place a container can be at."""

    PORT = "port"
    DEPOT = "depot"
    WAREHOUSE = "warehouse"


class ContainerStatus(TokenEnum):
    """Where a container sits in its equipment cycle."""

    IN_TRANSIT = "in_transit"
    DISCHARGED = "discharged"
    GATED_OUT = "gated_out"
    RETURNED = "returned"
    RETIRED = "retired"


class MoveKind(TokenEnum):
    """The moves that start or stop a charge clock."""

    DISCHARGE = "discharge"
    GATE_OUT = "gate_out"
    GATE_IN = "gate_in"
    EMPTY_RETURN = "empty_return"


class ChargeKind(TokenEnum):
    """Demurrage runs at the terminal; detention runs outside it."""

    DEMURRAGE = "demurrage"
    DETENTION = "detention"


class DayBasis(TokenEnum):
    """Whether free time is counted in calendar or working days."""

    CALENDAR = "calendar"
    WORKING = "working"


class BookingStatus(TokenEnum):
    """Lifecycle of a booking."""

    OPEN = "open"
    CLOSED = "closed"


class PeriodStatus(TokenEnum):
    """Lifecycle of a computed charge period."""

    OPEN = "open"
    CLOSED = "closed"
    NO_CHARGE = "no_charge"
    DISPUTED = "disputed"
    WAIVED = "waived"
    INVOICED = "invoiced"
    VOID = "void"


class DisputeStatus(TokenEnum):
    """Outcome of a customer dispute against a charge period."""

    OPEN = "open"
    UPHELD = "upheld"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


class InvoiceStatus(TokenEnum):
    """Settlement state of an invoice."""

    ISSUED = "issued"
    PARTIALLY_PAID = "partially_paid"
    PAID = "paid"
    CREDITED = "credited"
    WRITTEN_OFF = "written_off"
    VOID = "void"


class ChaseChannel(TokenEnum):
    """How a controller chased a promise."""

    CALL = "call"
    EMAIL = "email"
    LETTER = "letter"
    WHATSAPP = "whatsapp"
    VISIT = "visit"


class PaymentMethod(TokenEnum):
    """How money arrived."""

    BANK_TRANSFER = "bank_transfer"
    CARD = "card"
    CASH = "cash"
    CHEQUE = "cheque"
    CREDIT = "credit"
