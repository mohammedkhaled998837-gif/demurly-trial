"""The dunning run and the plans the desk has agreed to keep."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.dunning import dunning
from demurly.domain.instalments import cancel_plan, create_plan, settle_instalment
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _invoice(db: Database, world: World, *, issued_on: str = "2026-01-24") -> dict:
    """Ship the container, price the period and issue the invoice to chase."""
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    return create_invoice(
        db, actor="desk", customer_code=world.customer, issued_on=issued_on
    ).invoice


def _plan(db: Database, world: World, invoice: dict, **overrides: object) -> dict:
    fields: dict = {
        "actor": "credit-control",
        "invoice_number": invoice["number"],
        "parts": 2,
        "first_due": "2026-03-01",
    }
    fields.update(overrides)
    return create_plan(db, **fields)


def test_an_invoice_on_a_kept_plan_leaves_the_run(db: Database, world: World) -> None:
    """A letter the week after the agreement is how a desk teaches a customer it lies."""
    invoice = _invoice(db, world)
    _plan(db, world, invoice)
    run = dunning(db, as_of="2026-03-01", min_days=1)
    assert run["count"] == 0
    assert run["on_plan"] == "30.00"
    assert run["kept_plans"][0]["plan"] > 0
    assert run["kept_plans"][0]["next_due"] == "2026-03-01"


def test_the_run_can_still_be_asked_for_the_planned_invoices(db: Database, world: World) -> None:
    """The controller who wants everything in one list gets everything."""
    invoice = _invoice(db, world)
    _plan(db, world, invoice)
    run = dunning(db, as_of="2026-03-01", min_days=1, include_planned=True)
    assert run["count"] == 1
    assert run["kept_plans"] == []


def test_a_plan_with_a_slipped_part_stays_in_the_run(db: Database, world: World) -> None:
    """The agreement stopped being kept the day the first part did not arrive."""
    invoice = _invoice(db, world)
    _plan(db, world, invoice)
    run = dunning(db, as_of="2026-03-02", min_days=1)
    assert run["count"] == 1
    assert run["on_plan_cents"] == 0


def test_a_plan_kept_on_time_stays_out_of_the_run(db: Database, world: World) -> None:
    """One part paid on its day keeps the other part out of the letters."""
    invoice = _invoice(db, world)
    plan = _plan(db, world, invoice)
    settle_instalment(
        db, actor="cashier", instalment_id=plan["parts"][0]["id"], settled_on="2026-03-01"
    )
    run = dunning(db, as_of="2026-03-10", min_days=1)
    assert run["count"] == 0
    assert run["kept_plans"][0]["next_due"] == "2026-03-31"


def test_a_cancelled_plan_puts_the_invoice_back_in_the_run(db: Database, world: World) -> None:
    """Cancelling a plan is the desk saying the agreement is over."""
    invoice = _invoice(db, world)
    plan = _plan(db, world, invoice)
    cancel_plan(
        db,
        actor="credit-control",
        plan_id=plan["plan_id"],
        reason="customer stopped answering",
        cancelled_on="2026-03-04",
    )
    run = dunning(db, as_of="2026-03-10", min_days=1)
    assert run["count"] == 1
    assert run["on_plan_cents"] == 0


def test_the_cli_takes_the_flag_and_reports_what_is_on_plan(db: Database, world: World) -> None:
    """The flag is on the parser, and the register line survives the JSON path."""
    from demurly.cli.main import main

    invoice = _invoice(db, world)
    _plan(db, world, invoice)
    assert main(["--db", str(db.path), "report", "dunning", "--as-of", "2026-03-01"]) == 0
    assert (
        main(
            [
                "--db",
                str(db.path),
                "--json",
                "report",
                "dunning",
                "--as-of",
                "2026-03-01",
                "--include-planned",
            ]
        )
        == 0
    )
