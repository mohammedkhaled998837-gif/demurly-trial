"""Instalment plans: an overdue invoice split into dated parts."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain.instalments import (
    cancel_plan,
    create_plan,
    instalment_plans,
    plan_view,
    settle_instalment,
)
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def _invoice(db: Database, world: World, *, issued_on: str = "2026-01-24") -> dict:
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


def test_a_plan_splits_what_the_invoice_still_owes(db: Database, world: World) -> None:
    """Equal parts to the cent, and the last one takes the remainder."""
    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=3,
        first_due="2026-03-01",
        interval_days=30,
    )
    assert plan["total"] == "30.00"
    assert [part["amount"] for part in plan["parts"]] == ["10.00", "10.00", "10.00"]
    assert [part["due_on"] for part in plan["parts"]] == [
        "2026-03-01",
        "2026-03-31",
        "2026-04-30",
    ]
    assert plan["open"] is True


def test_the_parts_add_up_to_the_balance_exactly(db: Database, world: World) -> None:
    """A plan that rounds away a cent is a plan that never closes the invoice."""
    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=7,
        first_due="2026-03-01",
    )
    assert sum(part["amount_cents"] for part in plan["parts"]) == 3000
    assert plan["parts"][-1]["amount_cents"] == 3000 - (3000 // 7) * 6


def test_a_second_plan_on_the_same_invoice_is_refused(db: Database, world: World) -> None:
    """Two plans are two answers to when this will be paid."""
    invoice = _invoice(db, world)
    create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    with pytest.raises(DemurlyError) as refused:
        create_plan(
            db,
            actor="credit-control",
            invoice_number=invoice["number"],
            parts=2,
            first_due="2026-04-01",
        )
    assert refused.value.code is ErrorCode.TRANSITION_BLOCKED


def test_a_settled_invoice_cannot_be_split(db: Database, world: World) -> None:
    """There is nothing to split, and saying so is better than an empty plan."""
    from demurly.domain.payments import record_payment
    from demurly.specs.enums import PaymentMethod

    invoice = _invoice(db, world)
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        amount="30.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TRX-1",
    )
    with pytest.raises(DemurlyError) as refused:
        create_plan(
            db,
            actor="credit-control",
            invoice_number=invoice["number"],
            parts=2,
            first_due="2026-03-01",
        )
    assert refused.value.code is ErrorCode.INVOICE_STATE


def test_a_plan_needs_a_sane_number_of_parts(db: Database, world: World) -> None:
    """Twenty-four parts is a year of chasing; thirty is a typo."""
    invoice = _invoice(db, world)
    with pytest.raises(DemurlyError) as refused:
        create_plan(
            db, actor="desk", invoice_number=invoice["number"], parts=30, first_due="2026-03-01"
        )
    assert refused.value.code is ErrorCode.INVALID_VALUE
    with pytest.raises(DemurlyError):
        create_plan(
            db, actor="desk", invoice_number=invoice["number"], parts=0, first_due="2026-03-01"
        )


def test_settling_a_part_records_the_day(db: Database, world: World) -> None:
    """The plan is only useful if it knows which parts arrived."""
    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=3,
        first_due="2026-03-01",
    )
    updated = settle_instalment(
        db, actor="cashier", instalment_id=plan["parts"][0]["id"], settled_on="2026-03-02"
    )
    assert updated["paid"] == "10.00"
    assert updated["parts"][0]["settled_on"] == "2026-03-02"


def test_settling_the_same_part_twice_is_refused(db: Database, world: World) -> None:
    """A second click that does nothing is how the same money is recorded twice."""
    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    settle_instalment(
        db, actor="cashier", instalment_id=plan["parts"][0]["id"], settled_on="2026-03-02"
    )
    with pytest.raises(DemurlyError) as refused:
        settle_instalment(
            db, actor="cashier", instalment_id=plan["parts"][0]["id"], settled_on="2026-03-03"
        )
    assert refused.value.code is ErrorCode.TRANSITION_BLOCKED


def test_a_slipped_part_shows_as_overdue(db: Database, world: World) -> None:
    """A plan is only a plan while somebody watches it."""
    invoice = _invoice(db, world)
    create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    payload = instalment_plans(db, as_of="2026-04-15")
    assert payload["count"] == 1
    assert payload["slipped_count"] == 1
    # Both dates have passed and neither part arrived.
    assert payload["plans"][0]["overdue"] == "30.00"
    assert payload["plans"][0]["parts"][0]["days_left"] == -45


def test_a_cancelled_plan_leaves_the_register(db: Database, world: World) -> None:
    """Cancelling puts the invoice back in the dunning run."""
    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    cancelled = cancel_plan(
        db,
        actor="credit-control",
        plan_id=plan["plan_id"],
        reason="customer stopped answering",
        cancelled_on="2026-04-01",
    )
    assert cancelled["open"] is False
    assert instalment_plans(db, as_of="2026-04-15")["count"] == 0
    assert instalment_plans(db, as_of="2026-04-15", open_only=False)["count"] == 1


def test_a_plan_cannot_be_cancelled_twice(db: Database, world: World) -> None:
    """The second cancel would overwrite the reason the first one recorded."""
    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    cancel_plan(
        db,
        actor="credit-control",
        plan_id=plan["plan_id"],
        reason="no answer",
        cancelled_on="2026-04-01",
    )
    with pytest.raises(DemurlyError) as refused:
        cancel_plan(
            db,
            actor="credit-control",
            plan_id=plan["plan_id"],
            reason="again",
            cancelled_on="2026-04-02",
        )
    assert refused.value.code is ErrorCode.TRANSITION_BLOCKED


def test_the_register_says_what_is_due_next(db: Database, world: World) -> None:
    """A controller reads the next date, not the whole schedule."""
    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    settle_instalment(
        db, actor="cashier", instalment_id=plan["parts"][0]["id"], settled_on="2026-03-02"
    )
    row = instalment_plans(db, as_of="2026-03-10")["plans"][0]
    assert row["next_due"] == "2026-03-31"
    assert row["parts_left"] == 1
    assert row["paid"] == "15.00"


def test_the_register_rolls_up_by_trade(db: Database, world: World) -> None:
    """A controller asks which trade is being paid in parts, not just which account."""
    invoice = _invoice(db, world)
    create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    payload = instalment_plans(db, as_of="2026-02-20")
    assert payload["by_segment"][0]["segment"]
    assert payload["by_segment"][0]["total"] == "30.00"
    assert payload["by_segment"][0]["parts_left"] == 2


def test_a_payment_settles_the_parts_it_covers(db: Database, world: World) -> None:
    """A part that was paid but never stamped makes the desk chase a paid customer."""
    from demurly.domain.payments import record_payment
    from demurly.specs.enums import PaymentMethod

    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=3,
        first_due="2026-03-01",
    )
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-03-02",
        amount="20.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="TRX-77",
    )
    view = plan_view(db, plan_id=plan["plan_id"], as_of="2026-03-02")
    assert view["paid"] == "20.00"
    settled = [part["settled_on"] for part in view["parts"]]
    assert settled == ["2026-03-02", "2026-03-02", None]


def test_a_part_half_covered_stays_open(db: Database, world: World) -> None:
    """The plan agreed to whole parts, so a part half paid is not a part settled."""
    from demurly.domain.payments import record_payment
    from demurly.specs.enums import PaymentMethod

    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-03-02",
        amount="5.00",
        method=PaymentMethod.CASH,
        reference="CASH-1",
    )
    view = plan_view(db, plan_id=plan["plan_id"], as_of="2026-03-02")
    assert view["paid_cents"] == 0
    assert all(part["settled_on"] is None for part in view["parts"])


def test_a_cancelled_plan_is_not_settled_by_new_money(db: Database, world: World) -> None:
    """Cancelling ended the agreement, so later money does not revive its parts."""
    from demurly.domain.payments import record_payment
    from demurly.specs.enums import PaymentMethod

    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    cancel_plan(
        db,
        actor="credit-control",
        plan_id=plan["plan_id"],
        reason="customer stopped answering",
        cancelled_on="2026-03-01",
    )
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-03-02",
        amount="30.00",
        method=PaymentMethod.CASH,
        reference="CASH-2",
    )
    view = plan_view(db, plan_id=plan["plan_id"], as_of="2026-03-02")
    assert view["paid_cents"] == 0


def test_a_plan_can_be_renegotiated_in_one_move(db: Database, world: World) -> None:
    """Cancel and open by hand leaves a window where the invoice has no plan at all."""
    from demurly.domain.instalments import revise_plan

    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    revised = revise_plan(
        db,
        actor="credit-control",
        plan_id=plan["plan_id"],
        parts=4,
        first_due="2026-03-15",
        interval_days=14,
        note="customer asked for smaller parts",
        revised_on="2026-03-02",
    )
    assert revised["replaced_plan"] == plan["plan_id"]
    assert len(revised["parts"]) == 4
    assert revised["total"] == "30.00"
    assert revised["parts"][0]["due_on"] == "2026-03-15"
    old = plan_view(db, plan_id=plan["plan_id"], as_of="2026-03-02")
    assert old["open"] is False
    assert old["cancel_reason"] == "revised: customer asked for smaller parts"
    register = instalment_plans(db, as_of="2026-03-02")
    assert register["count"] == 1
    assert register["plans"][0]["plan_id"] == revised["plan_id"]


def test_a_plan_that_is_paid_up_cannot_be_renegotiated(db: Database, world: World) -> None:
    """There is nothing left to reschedule once every part has arrived."""
    from demurly.domain.instalments import revise_plan
    from demurly.domain.payments import record_payment
    from demurly.specs.enums import PaymentMethod

    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-03-01",
        amount="30.00",
        method=PaymentMethod.CASH,
        reference="CASH-9",
    )
    with pytest.raises(DemurlyError) as refused:
        revise_plan(
            db,
            actor="credit-control",
            plan_id=plan["plan_id"],
            parts=2,
            first_due="2026-04-01",
        )
    assert refused.value.code is ErrorCode.INVOICE_STATE


def test_a_cancelled_plan_cannot_be_renegotiated(db: Database, world: World) -> None:
    """The agreement is over; a new one is a new plan, not a revision."""
    from demurly.domain.instalments import revise_plan

    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    cancel_plan(
        db,
        actor="credit-control",
        plan_id=plan["plan_id"],
        reason="gone quiet",
        cancelled_on="2026-03-02",
    )
    with pytest.raises(DemurlyError) as refused:
        revise_plan(
            db,
            actor="credit-control",
            plan_id=plan["plan_id"],
            parts=2,
            first_due="2026-04-01",
        )
    assert refused.value.code is ErrorCode.TRANSITION_BLOCKED
