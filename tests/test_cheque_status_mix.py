"""A month where a third of the paper bounced is a month the drawer was careless."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.cheque_status_mix import cheque_status_mix
from demurly.domain.cheques import bounce_cheque, clear_cheque, register_cheque
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database

_SHIPPED: set[str] = set()


def _cheque(db: Database, world: World, *, reference: str) -> int:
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
        due_on="2026-02-10",
        amount="10.00",
        reference=reference,
        bank="NBE",
    )
    return int(cheque["id"])


def test_a_cleared_cheque_and_a_bounced_one_split_the_month(db: Database, world: World) -> None:
    good = _cheque(db, world, reference="CHQ-1")
    clear_cheque(db, actor="cashier", cheque_id=good, cleared_on="2026-02-10")
    bad = _cheque(db, world, reference="CHQ-2")
    bounce_cheque(db, actor="cashier", cheque_id=bad, bounced_on="2026-02-10", reason="no funds")
    payload = cheque_status_mix(db)
    assert payload["months"] == ["2026-02"]
    assert payload["cheques"] == 2
    shares = {row["status"]: row["share"] for row in payload["summary"]}
    assert shares["cleared"] == 50.0
    assert shares["bounced"] == 50.0
    assert len(payload["rows"]) == 2


def test_a_held_cheque_is_its_own_status(db: Database, world: World) -> None:
    _cheque(db, world, reference="CHQ-3")
    payload = cheque_status_mix(db)
    assert payload["summary"][0]["status"] == "held"
    assert payload["summary"][0]["share"] == 100.0
    assert payload["amount"] == "10.00"
