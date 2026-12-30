"""A cheque the bank refused twice is paper the desk should stop taking."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.cheque_redeposits import cheque_redeposits
from demurly.domain.cheques import bounce_cheque, redeposit_cheque, register_cheque
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _bounced(db: Database, world: World, *, reference: str = "CHQ-1001") -> int:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    cheque = register_cheque(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        due_on="2026-03-01",
        amount="30.00",
        reference=reference,
        bank="NBE",
        note="",
    )
    bounce_cheque(
        db,
        actor="cashier",
        cheque_id=int(cheque["id"]),
        bounced_on="2026-03-02",
        reason="insufficient funds",
    )
    return int(cheque["id"])


def test_paper_presented_again_is_named(db: Database, world: World) -> None:
    cheque_id = _bounced(db, world)
    redeposit_cheque(
        db, actor="cashier", cheque_id=cheque_id, due_on="2026-03-10", redeposited_on="2026-03-05"
    )
    payload = cheque_redeposits(db)
    assert payload["count"] == 1
    entry = payload["cheques"][0]
    assert entry["reference"] == "CHQ-1001"
    assert entry["redeposits"] == 1
    assert entry["last_due_on"] == "2026-03-10"
    assert entry["status"] == "held"
    assert payload["held"] == "30.00"


def test_paper_presented_twice_is_one_row(db: Database, world: World) -> None:
    cheque_id = _bounced(db, world)
    redeposit_cheque(
        db, actor="cashier", cheque_id=cheque_id, due_on="2026-03-10", redeposited_on="2026-03-05"
    )
    bounce_cheque(
        db,
        actor="cashier",
        cheque_id=cheque_id,
        bounced_on="2026-03-12",
        reason="insufficient funds",
    )
    redeposit_cheque(
        db,
        actor="supervisor",
        cheque_id=cheque_id,
        due_on="2026-03-20",
        redeposited_on="2026-03-15",
    )
    payload = cheque_redeposits(db, min_redeposits=2)
    assert payload["count"] == 1
    entry = payload["cheques"][0]
    assert entry["redeposits"] == 2
    assert sorted(entry["takers"]) == ["cashier", "supervisor"]
    assert payload["by_customer"][0]["customer"] == world.customer


def test_the_floor_hides_paper_presented_once(db: Database, world: World) -> None:
    cheque_id = _bounced(db, world)
    redeposit_cheque(
        db, actor="cashier", cheque_id=cheque_id, due_on="2026-03-10", redeposited_on="2026-03-05"
    )
    assert cheque_redeposits(db, min_redeposits=2)["count"] == 0


def test_the_redeposits_are_read_month_by_month(db: Database, world: World) -> None:
    """A month of returned cheques should stand on its own."""
    cheque_id = _bounced(db, world)
    redeposit_cheque(
        db, actor="cashier", cheque_id=cheque_id, due_on="2026-03-10", redeposited_on="2026-03-05"
    )
    payload = cheque_redeposits(db)
    month = payload["by_month"][0]
    assert month["month"] == "2026-03"
    assert month["cheques"] == 1
    assert main(["--db", str(db.path), "report", "cheque-redeposits", "--by-month"]) == 0
