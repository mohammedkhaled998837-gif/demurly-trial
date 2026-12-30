"""The error catalogue every layer refuses through.

Two kinds of refusal exist and they must never be confused:

* ``UNUSABLE`` (exit 2) - the request or the environment cannot be interpreted:
  malformed values, unknown references, a container number that fails its check
  digit, a missing database.
* ``NEGATIVE`` (exit 1) - the request was understood, but the current domain
  state forbids it: an incomplete clock, a dispute already decided, an invoice
  that cannot be voided. Nothing is written when a command refuses this way.

Every refusal carries a stable code so scripts and support can key on it
instead of on prose. Codes are append-only: a retired code is never reused.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, IntEnum
from typing import Any


class ExitStatus(IntEnum):
    """Documented process exit statuses."""

    OK = 0
    NEGATIVE = 1
    UNUSABLE = 2


@dataclass(frozen=True)
class ErrorSpec:
    """Static description of one refusal code."""

    code: str
    exit_status: ExitStatus
    summary: str


class ErrorCode(Enum):
    """Closed catalogue of refusal codes."""

    # Input and environment: exit 2.
    INVALID_VALUE = ErrorSpec(
        "DEMU-1001", ExitStatus.UNUSABLE, "A value falls outside its accepted domain"
    )
    UNKNOWN_FIELD = ErrorSpec("DEMU-1002", ExitStatus.UNUSABLE, "A field is not part of the record")
    MISSING_REFERENCE = ErrorSpec(
        "DEMU-1003", ExitStatus.UNUSABLE, "A referenced record does not exist"
    )
    DUPLICATE = ErrorSpec("DEMU-1004", ExitStatus.UNUSABLE, "A unique key is already taken")
    FRACTIONAL_CENTS = ErrorSpec(
        "DEMU-1005", ExitStatus.UNUSABLE, "A money amount has a fraction of a cent"
    )
    UNPARSEABLE_ROW = ErrorSpec("DEMU-1006", ExitStatus.UNUSABLE, "A row cannot be parsed")
    MISSING_FIELD = ErrorSpec("DEMU-1007", ExitStatus.UNUSABLE, "A required field is absent")
    NOT_FOUND = ErrorSpec("DEMU-1008", ExitStatus.UNUSABLE, "The record does not exist")
    INVALID_DATE = ErrorSpec("DEMU-1009", ExitStatus.UNUSABLE, "A date is not a valid ISO date")
    UNKNOWN_TOKEN = ErrorSpec("DEMU-1010", ExitStatus.UNUSABLE, "A token is not in its closed set")
    ACTOR_REQUIRED = ErrorSpec("DEMU-1011", ExitStatus.UNUSABLE, "A mutation needs a named actor")
    DATABASE_MISSING = ErrorSpec("DEMU-1012", ExitStatus.UNUSABLE, "The database file is absent")
    DATABASE_EXISTS = ErrorSpec("DEMU-1013", ExitStatus.UNUSABLE, "The database already exists")
    MIGRATION_CONFLICT = ErrorSpec(
        "DEMU-1014", ExitStatus.UNUSABLE, "Applied migrations do not match the catalogue"
    )
    BACKUP_INTEGRITY = ErrorSpec(
        "DEMU-1015", ExitStatus.UNUSABLE, "A backup fails its integrity checks"
    )
    UNSUPPORTED_FORMAT = ErrorSpec(
        "DEMU-1016", ExitStatus.UNUSABLE, "The file format is not supported here"
    )
    INVALID_CONTAINER_NUMBER = ErrorSpec(
        "DEMU-1017", ExitStatus.UNUSABLE, "A container number fails the ISO 6346 check digit"
    )
    UNKNOWN_COLUMN = ErrorSpec(
        "DEMU-1018", ExitStatus.UNUSABLE, "An import file carries an unknown column"
    )

    # Domain state: exit 1.
    TRANSITION_BLOCKED = ErrorSpec(
        "DEMU-2001", ExitStatus.NEGATIVE, "The lifecycle move is not allowed from this state"
    )
    EVENT_ORDER = ErrorSpec(
        "DEMU-2002", ExitStatus.NEGATIVE, "A move does not fit the order of the clock"
    )
    PERIOD_INCOMPLETE = ErrorSpec(
        "DEMU-2003", ExitStatus.NEGATIVE, "The charge clock has not closed yet"
    )
    PERIOD_OVERLAP = ErrorSpec(
        "DEMU-2004", ExitStatus.NEGATIVE, "A charge period already covers that window"
    )
    TARIFF_MISSING = ErrorSpec(
        "DEMU-2005", ExitStatus.NEGATIVE, "No tariff covers this carrier, type and charge"
    )
    DISPUTE_STATE = ErrorSpec(
        "DEMU-2006", ExitStatus.NEGATIVE, "The dispute does not allow this operation"
    )
    INVOICE_STATE = ErrorSpec(
        "DEMU-2007", ExitStatus.NEGATIVE, "The invoice does not allow this operation"
    )
    NOTHING_TO_INVOICE = ErrorSpec(
        "DEMU-2008", ExitStatus.NEGATIVE, "No billable period is waiting for an invoice"
    )
    INVOICE_OVERPAID = ErrorSpec(
        "DEMU-2009", ExitStatus.NEGATIVE, "The payment exceeds the outstanding balance"
    )
    OPEN_DISPUTE = ErrorSpec(
        "DEMU-2010", ExitStatus.NEGATIVE, "An undecided dispute blocks this operation"
    )
    CREDIT_LIMIT_EXCEEDED = ErrorSpec(
        "DEMU-2011", ExitStatus.NEGATIVE, "The invoice would exceed the customer credit limit"
    )
    BOOKING_CLOSED = ErrorSpec(
        "DEMU-2012", ExitStatus.NEGATIVE, "The booking is closed and takes no further moves"
    )
    CONTAINER_IN_USE = ErrorSpec(
        "DEMU-2013", ExitStatus.NEGATIVE, "The container still has an open clock"
    )
    PERIOD_STATE = ErrorSpec(
        "DEMU-2014", ExitStatus.NEGATIVE, "The charge period does not allow this operation"
    )
    PAYMENT_STATE = ErrorSpec(
        "DEMU-2015", ExitStatus.NEGATIVE, "The payment does not allow this operation"
    )
    TIME_BARRED = ErrorSpec(
        "DEMU-2016", ExitStatus.NEGATIVE, "The claim window for this period has closed"
    )

    @property
    def spec(self) -> ErrorSpec:
        """The static specification behind this code."""
        return self.value

    @property
    def code(self) -> str:
        """The stable code string, e.g. ``DEMU-1001``."""
        return self.value.code


# What a clerk should try next, per code. A refusal that only says "no" makes the
# operator read the source; one that says where to look is the whole difference
# between a tool a desk can run and a tool only its author can run.
HINTS: dict[str, str] = {
    "DEMU-1001": "check the value's range and units; money is integer cents",
    "DEMU-1002": "run the command with --help to see the fields it accepts",
    "DEMU-1003": "create the record it points at first, or correct the code",
    "DEMU-1004": "that key already exists; revise it instead of adding a second",
    "DEMU-1005": "give two decimal places at most",
    "DEMU-1006": "check the file's header row and quoting",
    "DEMU-1007": "a required option is missing; --help lists them",
    "DEMU-1008": "list the records first and copy the exact code",
    "DEMU-1009": "dates are ISO: yyyy-mm-dd",
    "DEMU-1010": "--help lists the accepted values",
    "DEMU-1011": "pass --actor with the name of the person making the change",
    "DEMU-1012": "run 'demurly init --db PATH' first",
    "DEMU-1013": "choose a new path, or open the existing ledger instead",
    "DEMU-1014": "the ledger was migrated by another build; run 'demurly doctor'",
    "DEMU-1015": "the archive is damaged or from a newer build; try another backup",
    "DEMU-1016": "export or import as CSV; other formats are not read here",
    "DEMU-1017": "re-check the number and its check digit against the box",
    "DEMU-1018": "compare the header row with the columns the import documents",
    "DEMU-2001": "look at the container's current state with 'container show'",
    "DEMU-2002": "record the moves in order: discharge, gate-out, empty return",
    "DEMU-2003": "record the closing move, or leave the clock open",
    "DEMU-2004": "reprice the existing period instead of computing a second one",
    "DEMU-2005": "add a tariff, or negotiate one for this customer",
    "DEMU-2006": "check the dispute's state with 'dispute list'",
    "DEMU-2007": "check the invoice's state with 'invoice show'",
    "DEMU-2008": "compute the clocks first; there is nothing billable yet",
    "DEMU-2009": "take a payment for the open balance, or use --allow-credit",
    "DEMU-2010": "decide the open dispute before billing that period",
    "DEMU-2011": "take a payment first, or raise the limit deliberately",
    "DEMU-2012": "reopen a booking only by opening a new one for the next movement",
    "DEMU-2013": "close the open clock before closing the booking, or pass --force",
    "DEMU-2014": "a void or invoiced period cannot be repriced; raise a credit note",
    "DEMU-2015": "the receipt is reversed or fully allocated; check 'payment list'",
    "DEMU-2016": "raise the invoice inside the customer's claim window, or pass "
    "--accept-time-barred with a reason",
}


class DemurlyError(Exception):
    """A refusal that carries its code, a specific detail and an exit status."""

    def __init__(
        self,
        code: ErrorCode,
        detail: str,
        *,
        field: str | None = None,
        hint: str | None = None,
    ) -> None:
        if not detail.strip():
            raise ValueError("a refusal needs a specific detail")
        self.code = code
        self.detail = detail
        self.field = field
        self.hint = hint if hint is not None else HINTS.get(code.code)
        super().__init__(f"{code.code}: {detail}")

    @property
    def exit_status(self) -> ExitStatus:
        """Process exit status this refusal maps to."""
        return self.code.spec.exit_status

    def as_dict(self) -> dict[str, Any]:
        """Machine-readable form used by ``--json`` output."""
        payload: dict[str, Any] = {
            "code": self.code.code,
            "detail": self.detail,
            "exit_status": int(self.exit_status),
        }
        if self.field is not None:
            payload["field"] = self.field
        if self.hint is not None:
            payload["hint"] = self.hint
        return payload


def describe_codes() -> list[dict[str, Any]]:
    """The whole catalogue, for ``demurly doctor codes`` and the docs test."""
    return [
        {
            "code": spec.code,
            "exit_status": int(spec.exit_status),
            "summary": spec.summary,
        }
        for spec in sorted((code.spec for code in ErrorCode), key=lambda spec: spec.code)
    ]
