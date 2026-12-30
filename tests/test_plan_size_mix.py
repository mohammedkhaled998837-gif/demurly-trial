"""A plan in two parts and one in twelve are reviewed differently."""

from __future__ import annotations

from conftest import World
from demurly.cli.main import main
from demurly.domain.instalments import create_plan
from demurly.domain.plan_size_mix import plan_size_mix
from demurly.store.db import Database
from money_helpers import invoice


def _plan(db: Database, world: World, *, parts: int) -> None:
    invoice(db, world, number="INV-1", total="120.00", due_on="2026-02-01")
    create_plan(db, actor="credit", invoice_number="INV-1", parts=parts, first_due="2026-02-01")


def test_a_plan_lands_under_its_parts(db: Database, world: World) -> None:
    _plan(db, world, parts=3)
    payload = plan_size_mix(db)
    assert payload["total"] == 1
    assert payload["open"] == 1
    assert payload["plans"][0]["parts"] == 3
    assert payload["plans"][0]["amount"] == "120.00"


def test_the_mix_reaches_the_parser(db: Database, world: World, capsys) -> None:
    _plan(db, world, parts=2)
    assert main(["--db", str(db.path), "report", "plan-size-mix"]) == 0
    assert "plans" in capsys.readouterr().out
