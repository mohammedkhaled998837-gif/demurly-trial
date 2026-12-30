"""The drawer as one position: how much paper, whose, and how concentrated."""

from __future__ import annotations

from conftest import World
from demurly.cli.main import main
from demurly.domain.cheques import register_cheque
from demurly.domain.drawer import drawer
from demurly.domain.registry import register_customer
from demurly.store.db import Database


def _cheque(db: Database, *, code: str, reference: str, due_on: str, amount: str) -> None:
    register_cheque(
        db,
        actor="cashier",
        customer_code=code,
        received_on="2026-01-02",
        due_on=due_on,
        amount=amount,
        reference=reference,
        bank="NBE",
    )


def test_the_drawer_says_what_is_in_it_and_when_it_can_be_presented(
    db: Database, world: World
) -> None:
    _cheque(db, code=world.customer, reference="CHQ-D1", due_on="2026-02-14", amount="30.00")
    payload = drawer(db, as_of="2026-02-10")
    assert payload["count"] == 1
    assert payload["total"] == "30.00"
    assert payload["due_this_week_cents"] == 3000


def test_paper_past_its_date_is_counted_apart(db: Database, world: World) -> None:
    """It is not paper the desk can present tomorrow without asking first."""
    _cheque(db, code=world.customer, reference="CHQ-D2", due_on="2026-02-01", amount="20.00")
    payload = drawer(db, as_of="2026-02-10")
    assert payload["overdue_cents"] == 2000
    assert payload["due_this_week_cents"] == 0


def test_one_account_holding_most_of_the_drawer_is_a_concentration(
    db: Database, world: World
) -> None:
    """Three accounts holding most of the paper is a risk the total hides."""
    register_customer(db, actor="setup", code="BETA", name="Beta Trading")
    _cheque(db, code=world.customer, reference="CHQ-D3", due_on="2026-02-20", amount="90.00")
    _cheque(db, code="BETA", reference="CHQ-D4", due_on="2026-02-20", amount="10.00")
    payload = drawer(db, as_of="2026-02-10")
    assert payload["by_customer"][0]["customer"] == world.customer
    assert payload["by_customer"][0]["share"] == 90.0
    assert payload["concentrated"] is True


def test_an_empty_drawer_says_so(db: Database, world: World) -> None:
    payload = drawer(db, as_of="2026-02-10")
    assert payload["count"] == 0
    assert payload["total_cents"] == 0
    assert payload["concentrated"] is False


def test_the_drawer_can_be_read_by_bank(db: Database, world: World) -> None:
    """A drawer that is mostly one bank's paper is a different risk from a spread one."""
    _cheque(db, code=world.customer, reference="CHQ-D6", due_on="2026-02-20", amount="30.00")
    payload = drawer(db, as_of="2026-02-10")
    assert payload["by_bank"][0]["bank"] == "NBE"
    assert payload["by_bank"][0]["share"] == 100.0


def test_the_bank_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    _cheque(db, code=world.customer, reference="CHQ-D7", due_on="2026-02-20", amount="30.00")
    assert (
        main(["--db", str(db.path), "report", "drawer", "--as-of", "2026-02-10", "--by-bank"]) == 0
    )
    assert "NBE" in capsys.readouterr().out


def test_the_drawer_can_be_read_by_the_month_it_matures(db: Database, world: World) -> None:
    """When the paper matures is what decides which month the cash arrives in."""
    _cheque(db, code=world.customer, reference="CHQ-D8", due_on="2026-02-20", amount="30.00")
    _cheque(db, code=world.customer, reference="CHQ-D9", due_on="2026-03-20", amount="10.00")
    payload = drawer(db, as_of="2026-02-10")
    months = {row["month"]: row for row in payload["by_month"]}
    assert months["2026-02"]["amount"] == "30.00"
    assert months["2026-03"]["amount"] == "10.00"


def test_the_month_view_reaches_the_parser(db: Database, world: World, capsys) -> None:
    _cheque(db, code=world.customer, reference="CHQ-D10", due_on="2026-02-20", amount="30.00")
    assert main(["--db", str(db.path), "report", "drawer", "--by-month"]) == 0
    assert "2026-02" in capsys.readouterr().out
