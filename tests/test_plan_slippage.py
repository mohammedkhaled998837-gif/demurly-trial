"""Whether the parts of an agreed plan arrive on the day they were agreed for."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.instalments import create_plan, settle_instalment
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.plan_slippage import plan_slippage
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _plan(db: Database, world: World, *, parts: int = 2) -> dict:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    invoice = create_invoice(
        db, actor="desk", customer_code=world.customer, issued_on="2026-01-24"
    ).invoice
    return create_plan(
        db,
        actor="credit-control",
        invoice_number=str(invoice["number"]),
        parts=parts,
        first_due="2026-02-01",
    )


def test_a_part_paid_on_its_day_is_on_time(db: Database, world: World) -> None:
    plan = _plan(db, world)
    settle_instalment(
        db, actor="cashier", instalment_id=int(plan["parts"][0]["id"]), settled_on="2026-02-01"
    )
    payload = plan_slippage(db, as_of="2026-02-10")
    assert payload["paid"] == 1
    assert payload["on_time_share"] == 100.0
    assert payload["average_late_days"] == 0.0


def test_a_late_part_carries_the_days_it_slipped(db: Database, world: World) -> None:
    plan = _plan(db, world)
    settle_instalment(
        db, actor="cashier", instalment_id=int(plan["parts"][0]["id"]), settled_on="2026-02-10"
    )
    payload = plan_slippage(db, as_of="2026-02-20")
    assert payload["on_time_share"] == 0.0
    assert payload["average_late_days"] == 9.0
    assert payload["by_customer"][0]["average_late_days"] == 9.0


def test_what_is_still_late_is_reported_apart(db: Database, world: World) -> None:
    """A part that has not arrived has an age, not a delay; the two never add up."""
    _plan(db, world)
    payload = plan_slippage(db, as_of="2026-03-15")
    assert payload["paid"] == 0
    assert payload["average_late_days"] == 0.0
    assert payload["late_today"] == 2
    assert payload["late_today_cents"] > 0


def test_the_report_answers_for_one_account(db: Database, world: World) -> None:
    _plan(db, world)
    payload = plan_slippage(db, as_of="2026-03-15", customer_code=world.customer)
    assert payload["count"] == 2
    assert payload["by_customer"][0]["customer"] == world.customer


def test_the_plan_parts_are_read_by_the_month_they_fell_due(db: Database, world: World) -> None:
    """A month where the plans broke should show against the months that held."""
    plan = _plan(db, world)
    settle_instalment(
        db, actor="cashier", instalment_id=int(plan["parts"][0]["id"]), settled_on="2026-02-01"
    )
    payload = plan_slippage(db, as_of="2026-02-10")
    month = payload["by_month"][0]
    assert month["month"] == "2026-02"
    assert month["paid"] == 1
    assert month["on_time_share"] == 100.0
    assert main(["--db", str(db.path), "report", "plan-slippage", "--by-month"]) == 0
