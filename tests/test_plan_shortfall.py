"""A plan is a promise about the whole invoice, not about part of it."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.instalments import create_plan
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.plan_shortfall import plan_shortfall
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database

_SHIPPED: set[str] = set()
_NUMBER: dict[int, str] = {}


def _number(db: Database, world: World) -> str:
    if str(db.path) not in _SHIPPED:
        ship(db, world)
        compute_period(
            db,
            actor="desk",
            container_number=world.container,
            booking_code=world.booking,
            kind=ChargeKind.DEMURRAGE,
        )
        created = create_invoice(
            db, actor="desk", customer_code=world.customer, issued_on="2026-01-24"
        )
        _SHIPPED.add(str(db.path))
        _NUMBER[str(db.path)] = str(created.invoice["number"])
    return _NUMBER[str(db.path)]


def test_a_plan_that_covers_the_bill_is_left_alone(db: Database, world: World) -> None:
    create_plan(
        db,
        actor="credit-control",
        invoice_number=_number(db, world),
        parts=3,
        first_due="2026-02-01",
    )
    assert plan_shortfall(db)["count"] == 0


def test_a_part_removed_leaves_a_gap_the_report_names(db: Database, world: World) -> None:
    """The parts no longer add up, and nobody agreed to carry the rest."""
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=_number(db, world),
        parts=3,
        first_due="2026-02-01",
    )
    db.connection.execute("DELETE FROM instalments WHERE id = ?", (int(plan["parts"][0]["id"]),))
    db.connection.commit()
    payload = plan_shortfall(db)
    assert payload["count"] == 1
    entry = payload["plans"][0]
    assert entry["invoice"] == _number(db, world)
    assert entry["gap_cents"] == int(plan["parts"][0]["amount_cents"])
    assert payload["gap_cents"] == entry["gap_cents"]
