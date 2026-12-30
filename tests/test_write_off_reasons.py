"""A reason that keeps coming back is a rule to change."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.invoice_adjustments import write_off_invoice
from demurly.domain.write_off_reasons import write_off_reasons
from demurly.store.db import Database
from money_helpers import bill

_SHIPPED: set[str] = set()


def _write_off(db: Database, world: World, *, amount: str, reason: str, actor: str) -> dict:
    if str(db.path) not in _SHIPPED:
        ship(db, world)
        _SHIPPED.add(str(db.path))
    invoice = bill(db, world)
    return write_off_invoice(
        db,
        actor=actor,
        number=str(invoice["number"]),
        written_on="2026-02-10",
        amount=amount,
        reason=reason,
    )


def test_the_reason_with_the_most_money_leads(db: Database, world: World) -> None:
    _write_off(db, world, amount="10.00", reason="customer gone", actor="desk")
    payload = write_off_reasons(db)
    assert payload["count"] == 1
    assert payload["write_offs"] == 1
    assert payload["amount"] == "10.00"
    entry = payload["reasons"][0]
    assert entry["reason"] == "customer gone"
    assert entry["invoices"] == 1
    assert entry["average"] == "10.00"
    assert entry["share"] == 100.0


def test_a_reversed_write_off_leaves_the_money(db: Database, world: World) -> None:
    """A withdrawal puts the balance back, so counting it would report the pounds twice."""
    from demurly.domain.invoice_adjustments import reverse_write_off

    written = _write_off(db, world, amount="10.00", reason="customer gone", actor="desk")
    reverse_write_off(
        db,
        actor="manager",
        number=str(written["invoice"]["number"]),
        reversed_on="2026-02-12",
        reason="customer paid after all",
    )
    payload = write_off_reasons(db)
    assert payload["write_offs"] == 0
    assert payload["amount"] == "0.00"
    assert payload["reasons"] == []
