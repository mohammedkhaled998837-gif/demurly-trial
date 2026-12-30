"""The claim window is a promise, and every late claim tests it again."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.dispute_windows import late_claims
from demurly.domain.disputes import open_dispute
from demurly.domain.period_admin import compute_period
from demurly.domain.registry import update_customer_terms
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _period(db: Database, world: World) -> int:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    return int(period["id"])


def _claim(db: Database, world: World, *, opened_on: str, window: int = 30) -> None:
    update_customer_terms(db, actor="setup", code=world.customer, claim_window_days=window)
    open_dispute(
        db,
        actor="desk",
        period_id=_period(db, world),
        opened_on=opened_on,
        reason="carrier delay in releasing the delivery order",
    )


def test_a_claim_inside_the_window_is_the_promise_working(db: Database, world: World) -> None:
    _claim(db, world, opened_on="2026-01-30")
    assert late_claims(db)["count"] == 0


def test_a_claim_after_the_window_is_named(db: Database, world: World) -> None:
    """The window closed and the desk was asked to honour it anyway."""
    _claim(db, world, opened_on="2026-04-30")
    payload = late_claims(db)
    assert payload["count"] == 1
    entry = payload["claims"][0]
    assert entry["customer"] == world.customer
    assert entry["window_days"] == 30
    assert entry["days_past_window"] > 0
    assert payload["worst_days"] == entry["days_past_window"]


def test_an_account_with_no_window_is_left_alone(db: Database, world: World) -> None:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    open_dispute(
        db,
        actor="desk",
        period_id=int(period["id"]),
        opened_on="2026-04-30",
        reason="late argument",
    )
    assert late_claims(db)["count"] == 0


def test_the_late_claims_are_read_month_by_month(db: Database, world: World) -> None:
    """A month of late arguments stands against the ones that arrived in time."""
    _claim(db, world, opened_on="2026-04-30")
    payload = late_claims(db)
    month = payload["by_month"][0]
    assert month["month"] == "2026-04"
    assert month["claims"] == 1
    assert main(["--db", str(db.path), "report", "late-claims", "--by-month"]) == 0
