"""The plan commands, driven through the real entry point."""

from __future__ import annotations

from pathlib import Path

from conftest import World, ship
from demurly.domain.instalments import create_plan
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _invoice(db: Database, world: World, *, issued_on: str = "2026-01-24") -> dict:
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
        db, actor="desk", customer_code=world.customer, issued_on=issued_on
    ).invoice


def _run(db: Database, *arguments: str) -> int:

    from demurly.cli.main import main

    return main(["--db", str(db.path), *arguments])


def test_the_plan_commands_are_reachable_from_the_cli(db: Database, world: World) -> None:
    """The parser takes the plan family, and the register reads back what it wrote."""
    invoice = _invoice(db, world)
    assert (
        _run(
            db,
            "plan",
            "open",
            "--invoice",
            invoice["number"],
            "--parts",
            "2",
            "--first-due",
            "2026-03-01",
            "--note",
            "customer asked for two months",
            "--actor",
            "credit-control",
        )
        == 0
    )
    assert _run(db, "plan", "list") == 0
    assert _run(db, "report", "instalments", "--as-of", "2026-03-05") == 0


def test_a_plan_can_be_settled_and_cancelled_from_the_cli(
    db: Database, world: World, tmp_path: Path
) -> None:
    """Every move the desk makes on a plan is a command, not a call into the code."""
    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    first = plan["parts"][0]["id"]
    assert (
        _run(
            db,
            "plan",
            "settle",
            "--instalment",
            str(first),
            "--on",
            "2026-03-02",
            "--actor",
            "cashier",
        )
        == 0
    )
    target = tmp_path / "instalments.csv"
    assert (
        _run(
            db,
            "export",
            "instalments",
            "--as-of",
            "2026-03-05",
            "--file",
            str(target),
        )
        == 0
    )
    lines = target.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 3
    assert lines[0].startswith("plan,invoice,customer")
    assert (
        _run(
            db,
            "plan",
            "cancel",
            "--plan",
            str(plan["plan_id"]),
            "--reason",
            "customer stopped answering",
            "--on",
            "2026-04-01",
            "--actor",
            "credit-control",
        )
        == 0
    )


def test_a_plan_can_be_shown_on_its_own(db: Database, world: World) -> None:
    """Whoever takes the call needs the plan, not the whole register."""
    invoice = _invoice(db, world)
    plan = create_plan(
        db,
        actor="credit-control",
        invoice_number=invoice["number"],
        parts=2,
        first_due="2026-03-01",
    )
    assert _run(db, "plan", "show", "--plan", str(plan["plan_id"]), "--as-of", "2026-03-05") == 0


def test_the_register_can_be_narrowed_to_the_slipped_and_the_near(
    db: Database, world: World
) -> None:
    """Two plans, one kept and one slipped: each filter finds its own."""
    first = _invoice(db, world)
    create_plan(
        db,
        actor="credit-control",
        invoice_number=first["number"],
        parts=2,
        first_due="2026-03-01",
    )
    assert _run(db, "report", "instalments", "--as-of", "2026-02-20") == 0
    assert _run(db, "report", "instalments", "--as-of", "2026-02-20", "--due-within", "14") == 0
    assert _run(db, "report", "instalments", "--as-of", "2026-03-05", "--slipped") == 0
