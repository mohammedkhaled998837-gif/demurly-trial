"""A small promise buys a week; a large one buys a quarter."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.promise_amount_mix import promise_amount_mix
from demurly.domain.promises import keep_promise, promise_payment
from demurly.store.db import Database
from money_helpers import bill

_NUMBERS: dict[str, str] = {}


def _billed(db: Database, world: World) -> str:
    if str(db.path) not in _NUMBERS:
        ship(db, world)
        _NUMBERS[str(db.path)] = str(bill(db, world)["number"])
    return _NUMBERS[str(db.path)]


def _promise(db: Database, world: World, *, amount: str) -> int:
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=_billed(db, world),
        promised_on="2026-02-05",
        amount=amount,
    )
    return int(promise["id"])


def test_a_promise_lands_in_its_money_band(db: Database, world: World) -> None:
    _promise(db, world, amount="10.00")
    payload = promise_amount_mix(db)
    assert payload["promises"] == 1
    assert payload["amount"] == "10.00"
    assert payload["bands"][0]["band"] == "under 100"
    assert payload["bands"][0]["share"] == 100.0


def test_a_kept_promise_lifts_the_band_share(db: Database, world: World) -> None:
    kept = _promise(db, world, amount="10.00")
    keep_promise(db, actor="cashier", promise_id=kept, kept_on="2026-02-05")
    _promise(db, world, amount="20.00")
    payload = promise_amount_mix(db)
    assert payload["kept"] == 1
    assert payload["promises"] == 2
    assert payload["bands"][0]["kept_share"] == 100.0
