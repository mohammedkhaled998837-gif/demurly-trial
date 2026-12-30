"""Twenty returns on the same words is paper that was never going to clear."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.cheque_return_reasons import cheque_return_reasons
from demurly.domain.cheques import bounce_cheque, register_cheque
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database

_SHIPPED: set[str] = set()


def _bounced(db: Database, world: World, *, reference: str, reason: str) -> int:
    if str(db.path) not in _SHIPPED:
        ship(db, world)
        compute_period(
            db,
            actor="desk",
            container_number=world.container,
            booking_code=world.booking,
            kind=ChargeKind.DEMURRAGE,
        )
        create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
        _SHIPPED.add(str(db.path))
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
        reason=reason,
    )
    return int(cheque["id"])


def test_a_return_is_counted_with_the_bank_s_reason(db: Database, world: World) -> None:
    _bounced(db, world, reference="CHQ-1", reason="insufficient funds")
    payload = cheque_return_reasons(db)
    assert payload["count"] == 1
    entry = payload["reasons"][0]
    assert entry["reason"] == "insufficient funds"
    assert entry["cheques"] == 1
    assert entry["amount"] == "30.00"
    assert payload["by_bank"][0]["bank"] == "NBE"


def test_the_same_answer_twice_is_one_finding(db: Database, world: World) -> None:
    _bounced(db, world, reference="CHQ-2", reason="Insufficient funds")
    _bounced(db, world, reference="CHQ-3", reason="insufficient funds ")
    payload = cheque_return_reasons(db)
    assert len(payload["reasons"]) == 1
    assert payload["reasons"][0]["cheques"] == 2
    assert payload["reasons"][0]["customers"] == 1


def test_the_returns_are_read_month_by_month(db: Database, world: World) -> None:
    """A month the bank refused several stands against the months it took them."""
    _bounced(db, world, reference="CHQ-5", reason="insufficient funds")
    payload = cheque_return_reasons(db)
    month = payload["by_month"][0]
    assert month["month"] == "2026-03"
    assert month["cheques"] == 1
    assert month["amount"] == "30.00"
    assert main(["--db", str(db.path), "report", "cheque-returns", "--by-month"]) == 0
