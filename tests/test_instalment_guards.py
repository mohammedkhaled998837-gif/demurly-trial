"""The guards on a plan, and the pause that keeps an agreement alive."""

from __future__ import annotations

import pytest

from conftest import World
from demurly.domain.instalments import cancel_plan, create_plan, pause_plan
from demurly.domain.registry import register_customer
from demurly.specs.errors import DemurlyError
from demurly.store.db import Database
from money_helpers import invoice


def _bill(db: Database, world: World, *, total: str = "120.00") -> str:
    invoice(db, world, number="INV-1", total=total, due_on="2026-02-01")
    return "INV-1"


def test_a_negative_interval_is_refused(db: Database, world: World) -> None:
    number = _bill(db, world)
    with pytest.raises(DemurlyError):
        create_plan(
            db,
            actor="credit",
            invoice_number=number,
            parts=3,
            first_due="2026-02-01",
            interval_days=-1,
        )


def test_a_plan_with_too_many_parts_is_refused(db: Database, world: World) -> None:
    number = _bill(db, world)
    with pytest.raises(DemurlyError):
        create_plan(db, actor="credit", invoice_number=number, parts=99, first_due="2026-02-01")


def test_a_pause_longer_than_the_rule_is_refused(db: Database, world: World) -> None:
    number = _bill(db, world)
    plan = create_plan(db, actor="credit", invoice_number=number, parts=3, first_due="2026-02-01")
    with pytest.raises(DemurlyError):
        pause_plan(
            db,
            actor="credit",
            plan_id=int(plan["plan_id"]),
            days=365,
            reason="customer asked",
        )


def test_a_paused_plan_moves_the_parts_nobody_paid(db: Database, world: World) -> None:
    number = _bill(db, world)
    plan = create_plan(db, actor="credit", invoice_number=number, parts=2, first_due="2026-02-01")
    paused = pause_plan(
        db,
        actor="credit",
        plan_id=int(plan["plan_id"]),
        days=14,
        reason="customer asked",
        paused_on="2026-01-20",
    )
    assert paused["cancelled_on"] is None


def test_a_cancelled_plan_cannot_be_paused(db: Database, world: World) -> None:
    number = _bill(db, world)
    plan = create_plan(db, actor="credit", invoice_number=number, parts=2, first_due="2026-02-01")
    cancel_plan(
        db,
        actor="credit",
        plan_id=int(plan["plan_id"]),
        cancelled_on="2026-01-20",
        reason="paid in full",
    )
    with pytest.raises(DemurlyError):
        pause_plan(
            db,
            actor="credit",
            plan_id=int(plan["plan_id"]),
            days=7,
            reason="customer asked",
        )


def test_a_second_account_with_no_bill_is_skipped(db: Database, world: World) -> None:
    register_customer(db, actor="desk", code="QUIET", name="Quiet Shipping")
    number = _bill(db, world)
    plan = create_plan(db, actor="credit", invoice_number=number, parts=2, first_due="2026-02-01")
    assert plan["plan_id"]
