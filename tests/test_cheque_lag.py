"""The further out a cheque is dated the longer the desk carries the customer."""

from __future__ import annotations

from conftest import World
from demurly.domain.cheque_lag import cheque_lag
from demurly.domain.cheques import cancel_cheque, register_cheque
from demurly.store.db import Database


def _cheque(db: Database, world: World, *, reference: str, due_on: str) -> int:
    cheque = register_cheque(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-01",
        due_on=due_on,
        amount="20.00",
        reference=reference,
        bank="NBE",
    )
    return int(cheque["id"])


def test_a_cheque_due_next_week_lands_in_the_first_band(db: Database, world: World) -> None:
    _cheque(db, world, reference="CHQ-1", due_on="2026-02-05")
    payload = cheque_lag(db)
    assert payload["cheques"] == 1
    assert payload["longest_lag_days"] == 4
    assert payload["average_lag_days"] == 4.0
    assert payload["bands"][0]["band"] == "same week"
    assert payload["bands"][0]["share"] == 100.0


def test_a_cheque_dated_a_quarter_out_is_in_its_own_band(db: Database, world: World) -> None:
    _cheque(db, world, reference="CHQ-1", due_on="2026-02-05")
    _cheque(db, world, reference="CHQ-2", due_on="2026-05-15")
    payload = cheque_lag(db)
    counts = {row["band"]: row["cheques"] for row in payload["bands"]}
    assert counts["same week"] == 1
    assert counts["beyond a quarter"] == 1
    assert payload["amount"] == "40.00"
    assert payload["longest_lag_days"] == 103


def test_a_cancelled_cheque_was_never_money(db: Database, world: World) -> None:
    cheque_id = _cheque(db, world, reference="CHQ-1", due_on="2026-02-05")
    cancel_cheque(
        db, actor="cashier", cheque_id=cheque_id, cancelled_on="2026-02-02", reason="replaced"
    )
    payload = cheque_lag(db)
    assert payload["cheques"] == 0
    assert payload["amount"] == "0.00"
