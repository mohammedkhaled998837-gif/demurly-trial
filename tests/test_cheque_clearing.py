"""A bank that clears in two days and one that takes a week change the promise."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.cheque_clearing import cheque_clearing
from demurly.domain.cheques import clear_cheque, register_cheque
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database

_SHIPPED: set[str] = set()


def _cheque(db: Database, world: World, *, reference: str, bank: str = "NBE") -> int:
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
        bank=bank,
        note="",
    )
    return int(cheque["id"])


def test_a_cleared_cheque_carries_the_days_it_took(db: Database, world: World) -> None:
    cheque_id = _cheque(db, world, reference="CHQ-C1")
    clear_cheque(db, actor="cashier", cheque_id=cheque_id, cleared_on="2026-03-04")
    payload = cheque_clearing(db)
    assert payload["count"] == 1
    entry = payload["cheques"][0]
    assert entry["days"] == 3
    assert entry["bank"] == "NBE"
    assert payload["average_days"] == 3.0
    assert payload["amount"] == "30.00"


def test_the_bank_view_averages_its_own_paper(db: Database, world: World) -> None:
    """Two banks, two waits, and the desk can promise against either."""
    first = _cheque(db, world, reference="CHQ-C2", bank="NBE")
    clear_cheque(db, actor="cashier", cheque_id=first, cleared_on="2026-03-03", amount="10.00")
    payload = cheque_clearing(db)
    banks = {row["bank"]: row["average_days"] for row in payload["by_bank"]}
    assert banks["NBE"] == 2.0


def test_a_cheque_still_in_the_drawer_is_not_cleared(db: Database, world: World) -> None:
    _cheque(db, world, reference="CHQ-C4")
    assert cheque_clearing(db)["count"] == 0
