"""One account taking most of the goodwill is a rate that is wrong."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.period_adjust import waive_period
from demurly.domain.period_admin import compute_period
from demurly.domain.waiver_by_customer import waiver_by_customer
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database

_SHIPPED: set[str] = set()
_PERIOD: dict[tuple[int, str], int] = {}


def _period(db: Database, world: World, kind: ChargeKind) -> int:
    if str(db.path) not in _SHIPPED:
        ship(db, world)
        _SHIPPED.add(str(db.path))
    key = (str(db.path), kind.value)
    if key not in _PERIOD:
        computed = compute_period(
            db,
            actor="desk",
            container_number=world.container,
            booking_code=world.booking,
            kind=kind,
        )
        _PERIOD[key] = int(computed["id"])
    return _PERIOD[key]


def _waive(db: Database, world: World, *, kind: ChargeKind, amount: str) -> None:
    waive_period(
        db,
        actor="desk",
        period_id=_period(db, world, kind),
        waived_on="2026-01-22",
        amount=amount,
        reason="goodwill",
    )


def test_the_account_that_was_given_the_most_leads(db: Database, world: World) -> None:
    _waive(db, world, kind=ChargeKind.DEMURRAGE, amount="12.00")
    payload = waiver_by_customer(db)
    assert payload["count"] == 1
    assert payload["waivers"] == 1
    assert payload["amount"] == "12.00"
    entry = payload["accounts"][0]
    assert entry["customer"] == world.customer
    assert entry["share"] == 100.0
    assert entry["average"] == "12.00"


def test_two_waivers_on_one_account_are_one_line(db: Database, world: World) -> None:
    _waive(db, world, kind=ChargeKind.DEMURRAGE, amount="6.00")
    _waive(db, world, kind=ChargeKind.DETENTION, amount="4.00")
    payload = waiver_by_customer(db)
    assert payload["count"] == 1
    assert payload["waivers"] == 2
    assert payload["amount"] == "10.00"
    assert payload["accounts"][0]["average"] == "5.00"
    assert payload["accounts"][0]["periods"] == 2
