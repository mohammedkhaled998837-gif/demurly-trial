"""The plans the desk lost: why they ended and what they were worth."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.domain.instalments import cancel_plan, create_plan, settle_instalment
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.plan_losses import plan_losses
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database
from demurly.store.query import find_one


def _invoice(db: Database, world: World) -> dict:
    """Ship the container, price the period and issue the invoice a plan splits."""
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    return create_invoice(
        db, actor="desk", customer_code=world.customer, issued_on="2026-01-24"
    ).invoice


def _lost_plan(db: Database, world: World, *, reason: str, cancelled_on: str) -> dict:
    """Agree a plan on the one invoice this world has and cancel it."""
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
        reason=reason,
        cancelled_on=cancelled_on,
    )
    return plan


def test_a_cancelled_plan_is_counted_with_its_reason(db: Database, world: World) -> None:
    """The reason at the counter is the only place the loss is written down."""
    _lost_plan(db, world, reason="customer stopped answering", cancelled_on="2026-03-20")
    payload = plan_losses(db)
    assert payload["count"] == 1
    assert payload["losses"][0]["reason"] == "customer stopped answering"
    assert payload["unpaid"] == "30.00"
    assert payload["by_reason"][0]["plans"] == 1


def test_the_reasons_are_grouped_and_the_months_counted(db: Database, world: World) -> None:
    """The rollup says the same thing the list does, in the shape a controller reads."""
    _lost_plan(db, world, reason="customer stopped answering", cancelled_on="2026-03-20")
    payload = plan_losses(db)
    assert payload["by_reason"][0]["reason"] == "customer stopped answering"
    assert payload["by_reason"][0]["plans"] == 1
    assert payload["by_reason"][0]["unpaid"] == "30.00"
    assert [row["month"] for row in payload["by_month"]] == ["2026-03"]


def test_only_what_was_not_paid_counts_as_lost(db: Database, world: World) -> None:
    """A part that arrived before the plan ended is not part of the loss."""
    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    settle_instalment(
        db, actor="cashier", instalment_id=plan["parts"][0]["id"], settled_on="2026-03-01"
    )
    cancel_plan(
        db,
        actor="credit-control",
        plan_id=plan["plan_id"],
        reason="half paid then went quiet",
        cancelled_on="2026-03-20",
    )
    payload = plan_losses(db)
    assert payload["losses"][0]["paid"] == "15.00"
    assert payload["unpaid"] == "15.00"


def test_the_report_can_be_narrowed_to_a_window_and_a_count(db: Database, world: World) -> None:
    """A month-end question wants the month, not the file."""
    _lost_plan(db, world, reason="gone quiet", cancelled_on="2026-03-20")
    assert plan_losses(db, since="2026-04-01")["count"] == 0
    assert plan_losses(db, since="2026-03-01")["count"] == 1
    assert plan_losses(db, top=1)["count"] == 1


def test_a_silly_top_is_refused(db: Database, world: World) -> None:
    """Zero rows is not a report."""
    with pytest.raises(DemurlyError) as refused:
        plan_losses(db, top=0)
    assert refused.value.code is ErrorCode.INVALID_VALUE


def test_the_report_and_the_booking_accrual_are_on_the_surface(db: Database, world: World) -> None:
    """Both reach the parser, and the booking view prices its own running clocks."""
    from demurly.cli.main import main

    _lost_plan(db, world, reason="gone quiet", cancelled_on="2026-03-20")
    assert main(["--db", str(db.path), "report", "plans-lost"]) == 0
    assert (
        main(
            [
                "--db",
                str(db.path),
                "booking",
                "show",
                "--code",
                world.booking,
                "--accrual",
                "--as-of",
                "2026-01-25",
            ]
        )
        == 0
    )


def test_the_lost_plans_can_be_written_as_csv(db: Database, world: World, tmp_path) -> None:
    """A pricing conversation needs the file, not a screen."""
    from demurly.domain.csv_export_registers import export_plan_losses

    _lost_plan(db, world, reason="customer stopped answering", cancelled_on="2026-03-20")
    target = tmp_path / "losses.csv"
    result = export_plan_losses(db, path=target, since="2026-03-01")
    assert result["rows"] == 1
    assert result["unpaid"] == "30.00"
    lines = target.read_text(encoding="utf-8").strip().splitlines()
    assert lines[0].startswith("plan,invoice,customer,created_on,cancelled_on,reason")
    assert len(lines) == 2


def test_the_export_command_is_on_the_surface(db: Database, world: World, tmp_path) -> None:
    """export plan-losses is a command, not a call into the code."""
    from demurly.cli.main import main

    _lost_plan(db, world, reason="gone quiet", cancelled_on="2026-03-20")
    target = tmp_path / "losses.csv"
    assert main(["--db", str(db.path), "export", "plan-losses", "--file", str(target)]) == 0


def test_the_lost_plans_roll_up_per_account(db: Database, world: World) -> None:
    """One account losing two plans is a credit decision, not two separate mishaps."""
    from demurly.domain.plan_losses import plan_losses

    invoice = _invoice(db, world)
    for cancelled_on in ("2026-03-20", "2026-03-21"):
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
            reason="customer asked",
            cancelled_on=cancelled_on,
        )
    payload = plan_losses(db)
    account = payload["by_customer"][0]
    assert account["customer"] == world.customer
    assert account["plans"] == 2
    assert account["unpaid_cents"] > 0


def test_the_account_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    from demurly.cli.main import main

    _lost_plan(db, world, reason="customer asked", cancelled_on="2026-03-20")
    assert main(["--db", str(db.path), "report", "plans-lost", "--by-customer"]) == 0
    assert world.customer in capsys.readouterr().out


def test_a_pause_moves_only_what_is_left(db: Database, world: World) -> None:
    """A customer asking for a month is asking for the calendar, not the debt."""
    from demurly.domain.instalments import pause_plan, settle_instalment

    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    first = plan["parts"][0]
    settle_instalment(db, actor="cashier", instalment_id=int(first["id"]), settled_on="2026-03-02")
    paused = pause_plan(
        db, actor="credit-control", plan_id=int(plan["plan_id"]), days=30, reason="seasonal"
    )
    parts = {part["id"]: part for part in paused["parts"]}
    assert parts[int(first["id"])]["due_on"] == first["due_on"]
    assert parts[int(first["id"])]["settled_on"] == "2026-03-02"
    assert paused["parts"][1]["due_on"] == "2026-04-30"


def test_a_pause_writes_the_reason_onto_the_plan(db: Database, world: World) -> None:
    from demurly.domain.instalments import pause_plan

    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    pause_plan(
        db, actor="credit-control", plan_id=int(plan["plan_id"]), days=14, reason="port closure"
    )
    stored = find_one(
        db.connection,
        "SELECT note FROM instalment_plans WHERE id = :id",
        {"id": int(plan["plan_id"])},
    )
    assert "port closure" in str(stored["note"])
    assert "14d" in str(stored["note"])


def test_a_pause_that_moves_nothing_is_refused(db: Database, world: World) -> None:
    from demurly.domain.instalments import pause_plan

    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=1,
        first_due="2026-03-01",
    )
    settle_instalment(
        db,
        actor="cashier",
        instalment_id=int(plan["parts"][0]["id"]),
        settled_on="2026-03-02",
    )
    with pytest.raises(DemurlyError) as refusal:
        pause_plan(
            db, actor="credit-control", plan_id=int(plan["plan_id"]), days=30, reason="asked"
        )
    assert refusal.value.code == ErrorCode.INVOICE_STATE


def test_the_pause_reaches_the_parser(db: Database, world: World) -> None:
    from demurly.cli.main import main

    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    assert (
        main(
            [
                "--db",
                str(db.path),
                "plan",
                "pause",
                "--plan",
                str(plan["plan_id"]),
                "--days",
                "30",
                "--reason",
                "seasonal",
                "--actor",
                "credit-control",
            ]
        )
        == 0
    )


def test_the_plans_roll_up_per_account(db: Database, world: World) -> None:
    """A customer with three plans running is a customer whose book is on terms."""
    from demurly.domain.instalments import instalment_plans

    invoice = _invoice(db, world)
    create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    payload = instalment_plans(db, as_of="2026-03-15")
    row = payload["by_customer"][0]
    assert row["customer"] == world.customer
    assert row["plans"] == 1
    assert row["overdue_cents"] > 0
    assert row["next_due"] == "2026-03-01"


def test_the_account_rollup_reaches_the_parser(db: Database, world: World, capsys) -> None:
    from demurly.cli.main import main

    invoice = _invoice(db, world)
    create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    assert main(["--db", str(db.path), "report", "instalments", "--by-customer"]) == 0
    assert world.customer in capsys.readouterr().out


def test_the_lost_plans_say_who_cancelled_them(db: Database, world: World) -> None:
    """Giving up on an agreement is a decision with a hand behind it."""
    _lost_plan(db, world, reason="customer asked", cancelled_on="2026-03-20")
    payload = plan_losses(db)
    actor = payload["by_actor"][0]
    assert actor["cancelled_by"] == "credit-control"
    assert actor["plans"] == 1


def test_the_actor_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    from demurly.cli.main import main

    _lost_plan(db, world, reason="customer asked", cancelled_on="2026-03-20")
    assert main(["--db", str(db.path), "report", "plans-lost", "--by-actor"]) == 0
    assert "credit-control" in capsys.readouterr().out
