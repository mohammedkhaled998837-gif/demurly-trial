"""A bank whose paper keeps coming back is worth knowing."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.cheque_bank_mix import cheque_bank_mix
from demurly.domain.cheques import bounce_cheque, clear_cheque, register_cheque
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database

_SHIPPED: set[str] = set()


def _cheque(db: Database, world: World, *, reference: str, bank: str, amount: str = "20.00") -> int:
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
        amount=amount,
        reference=reference,
        bank=bank,
    )
    return int(cheque["id"])


def test_a_bank_that_bounces_leads_the_bounce_share(db: Database, world: World) -> None:
    good = _cheque(db, world, reference="CHQ-1", bank="NBE")
    clear_cheque(db, actor="cashier", cheque_id=good, cleared_on="2026-02-10")
    bad = _cheque(db, world, reference="CHQ-2", bank="Banque Misr")
    bounce_cheque(db, actor="cashier", cheque_id=bad, bounced_on="2026-02-10", reason="no funds")
    payload = cheque_bank_mix(db)
    assert payload["count"] == 2
    assert payload["cheques"] == 2
    assert payload["amount"] == "40.00"
    by_bank = {row["bank"]: row for row in payload["banks"]}
    assert by_bank["NBE"]["bounce_share"] == 0.0
    assert by_bank["Banque Misr"]["bounce_share"] == 100.0
    assert by_bank["Banque Misr"]["bounced"] == 1


def test_a_cheque_with_no_bank_is_its_own_line(db: Database, world: World) -> None:
    _cheque(db, world, reference="CHQ-3", bank="")
    payload = cheque_bank_mix(db)
    assert payload["banks"][0]["bank"] == "not recorded"
    assert payload["banks"][0]["held"] == 1
    assert payload["banks"][0]["bounce_share"] == 0.0
