"""A note raised the same day is a keying slip; one a month later is an argument."""

from __future__ import annotations

from conftest import World
from demurly.domain.adjustment_lag import adjustment_lag
from demurly.domain.invoice_adjustments import credit_invoice
from demurly.store.db import Database
from money_helpers import invoice


def _bill(db: Database, world: World, *, number: str = "INV-1", total: str = "50.00") -> str:
    invoice(db, world, number=number, total=total, due_on="2026-02-01")
    return number


def test_a_note_raised_the_same_day_is_counted_apart(db: Database, world: World) -> None:
    number = _bill(db, world)
    credit_invoice(
        db,
        actor="billing",
        number=number,
        issued_on="2026-01-05",
        amount="5.00",
        reason="rate keyed wrong",
    )
    payload = adjustment_lag(db)
    assert payload["count"] == 1
    assert payload["same_day"] == 1
    assert payload["later"] == 0
    assert payload["average_days"] == 0.0
    assert payload["amount"] == "5.00"
    assert payload["notes"][0]["reason"] == "rate keyed wrong"


def test_a_note_raised_a_month_later_is_the_other_band(db: Database, world: World) -> None:
    number = _bill(db, world)
    credit_invoice(
        db,
        actor="billing",
        number=number,
        issued_on="2026-02-04",
        amount="5.00",
        reason="customer argued",
    )
    payload = adjustment_lag(db)
    assert payload["later"] == 1
    assert payload["same_day"] == 0
    assert payload["average_days"] == 30.0
    assert payload["notes"][0]["customer"] == world.customer
