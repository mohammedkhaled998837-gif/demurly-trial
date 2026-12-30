"""Paper in the drawer after its date is money the desk has not collected."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.cheques import register_cheque
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.unpresented_cheques import unpresented_cheques
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _cheque(db: Database, world: World, *, due_on: str = "2026-03-01") -> int:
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
        due_on=due_on,
        amount="30.00",
        reference="CHQ-U1",
        bank="NBE",
        note="",
    )
    return int(cheque["id"])


def test_paper_not_yet_due_is_left_alone(db: Database, world: World) -> None:
    _cheque(db, world)
    assert unpresented_cheques(db, as_of="2026-02-20")["count"] == 0


def test_paper_past_its_date_is_named(db: Database, world: World) -> None:
    """The customer funded it and the desk has not collected."""
    _cheque(db, world)
    payload = unpresented_cheques(db, as_of="2026-03-11")
    assert payload["count"] == 1
    entry = payload["cheques"][0]
    assert entry["reference"] == "CHQ-U1"
    assert entry["days_past"] == 10
    assert payload["oldest_days"] == 10
    assert payload["by_bank"][0]["bank"] == "NBE"


def test_the_grace_takes_the_recent_ones_off(db: Database, world: World) -> None:
    _cheque(db, world)
    assert unpresented_cheques(db, as_of="2026-03-11", grace_days=14)["count"] == 0
