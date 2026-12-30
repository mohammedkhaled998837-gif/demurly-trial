"""How long the desk takes to bill the work it has already done."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.billing_lag import billing_lag
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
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


def test_a_billed_period_carries_the_days_it_waited(db: Database, world: World) -> None:
    """The lag is from the day the clock closed to the day the bill went out."""
    _period(db, world)
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-28")
    payload = billing_lag(db)
    row = payload["periods"][0]
    assert row["waiting"] is False
    assert row["issued_on"] == "2026-01-28"
    assert row["days"] == 16
    assert payload["average_days"] == 16.0


def test_an_unbilled_period_is_reported_as_waiting(db: Database, world: World) -> None:
    """A finished clock nobody billed is the worst case of the same problem."""
    _period(db, world)
    payload = billing_lag(db)
    assert payload["waiting"] == 1
    assert payload["periods"][0]["waiting"] is True
    assert payload["by_customer"][0]["waiting"] == 1


def test_the_lag_answers_for_one_account(db: Database, world: World) -> None:
    _period(db, world)
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    payload = billing_lag(db, customer_code=world.customer)
    assert payload["count"] == 1
    assert payload["by_customer"][0]["customer"] == world.customer


def test_the_slow_ones_can_be_singled_out(db: Database, world: World) -> None:
    _period(db, world)
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    assert billing_lag(db, min_days=30)["count"] == 0


def test_the_lag_is_read_by_the_month_billed(db: Database, world: World) -> None:
    """A month where the desk fell behind should not be averaged into the year."""
    _period(db, world)
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-28")
    payload = billing_lag(db)
    month = payload["by_month"][0]
    assert month["month"] == "2026-01"
    assert month["average_days"] == 16.0
    assert main(["--db", str(db.path), "report", "billing-lag", "--by-month"]) == 0
