"""The month-end invoice run: everyone with periods waiting, refusals included."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.invoice_run import invoice_run
from demurly.domain.period_admin import compute_period
from demurly.domain.registry import register_customer
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def test_the_run_invoices_the_customer_with_periods_waiting(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    register_customer(db, actor="setup", code="IDLE", name="Idle Trading")
    payload = invoice_run(db, actor="billing", issued_on="2026-01-31")
    assert [item["customer"] for item in payload["raised"]] == [world.customer]
    assert payload["total_cents"] == 3000
    assert payload["refused"] == []


def test_a_second_run_raises_nothing_because_nothing_is_waiting(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    invoice_run(db, actor="billing", issued_on="2026-01-31")
    payload = invoice_run(db, actor="billing", issued_on="2026-01-31")
    assert payload["raised"] == []
    assert payload["total_cents"] == 0


def test_the_run_names_the_customer_it_could_not_invoice(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    from demurly.domain.registry import update_customer_terms

    update_customer_terms(db, actor="credit", code=world.customer, credit_limit_cents=1000)
    payload = invoice_run(db, actor="billing", issued_on="2026-01-31")
    assert payload["raised"] == []
    assert payload["refused"][0]["customer"] == world.customer
    assert payload["refused"][0]["code"] == "DEMU-2011"
