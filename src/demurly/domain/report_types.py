"""The shapes the reports return, so a reader and a type checker agree on them.

A report that returns ``dict[str, Any]`` cannot be checked: a command that reads
``payload["amount"]`` when the domain wrote ``amount_cents`` compiles and fails at
runtime, which is how the invoice-outliers report came to raise on an empty book. Each
report that has been given a shape here is annotated with it, and the shape is what the
tests and the commands are written against.
"""

from __future__ import annotations

from typing import TypedDict


class BillingLagPeriod(TypedDict):
    """One charge period and the bill that did or did not follow it."""

    customer: str
    container: str
    kind: str
    end_on: str
    invoice: str | None
    issued_on: str | None
    days: int | None
    amount: str
    amount_cents: int
    waiting: bool


class BillingLagCustomer(TypedDict):
    """One account's share of the lag."""

    customer: str
    periods: int
    waiting: int
    average_days: float
    amount: str
    amount_cents: int


class BillingLagMonth(TypedDict):
    """One month of periods and how late they were billed."""

    month: str
    periods: int
    waiting: int
    average_days: float
    amount: str
    amount_cents: int


class BillingLagReport(TypedDict):
    """The whole lag report."""

    customer: str | None
    min_days: int
    periods: list[BillingLagPeriod]
    count: int
    waiting: int
    average_days: float
    by_customer: list[BillingLagCustomer]
    by_month: list[BillingLagMonth]


class ExposureRow(TypedDict):
    """One account's credit position."""

    customer: str
    outstanding_cents: int
    outstanding: str
    credit_cents: int
    credit: str
    credit_limit: str
    credit_limit_cents: int
    headroom: str
    promised_cents: int
    promised: str
    cheques_cents: int
    cheques: str
    cheques_held: int
    planned_cents: int
    planned: str
    planned_parts: int
    expected_cents: int
    expected: str
    over_limit: bool


class ExposureReport(TypedDict):
    """The whole exposure report."""

    customer: str | None
    over_limit_only: bool
    customers: list[ExposureRow]
    segments: list[dict[str, object]]
    over_limit: list[str]
    total_outstanding_cents: int


class StopReasonRow(TypedDict):
    """One reason the clock was stopped."""

    reason: str
    stops: int
    days: int
    average_days: float
    containers: int
    share_of_days: float


class StopReasonReport(TypedDict):
    """The whole stop-reason report."""

    reasons: list[StopReasonRow]
    count: int
    stops: int
    days: int


class WaiverReasonRow(TypedDict):
    """One reason money was given away."""

    reason: str
    waivers: int
    periods: int
    amount_cents: int
    amount: str
    average: str
    share: float


class WaiverReasonReport(TypedDict):
    """The whole waiver-reason report."""

    reasons: list[WaiverReasonRow]
    count: int
    waivers: int
    amount_cents: int
    amount: str


__all__ = [
    "BillingLagCustomer",
    "BillingLagMonth",
    "BillingLagPeriod",
    "BillingLagReport",
    "ExposureReport",
    "ExposureRow",
    "StopReasonReport",
    "StopReasonRow",
    "WaiverReasonReport",
    "WaiverReasonRow",
]
