"""A reason carrying most of the waived money is a rule to change."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.period_adjust import waive_period
from demurly.domain.period_admin import compute_period
from demurly.domain.waiver_reasons import waiver_reasons
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database

_SHIPPED: set[str] = set()
_PERIODS: dict[tuple[int, str], int] = {}


def _period(db: Database, world: World, kind: ChargeKind) -> int:
    if str(db.path) not in _SHIPPED:
        ship(db, world)
        _SHIPPED.add(str(db.path))
    key = (str(db.path), kind.value)
    if key not in _PERIODS:
        computed = compute_period(
            db,
            actor="desk",
            container_number=world.container,
            booking_code=world.booking,
            kind=kind,
        )
        _PERIODS[key] = int(computed["id"])
    return _PERIODS[key]


def _waive(db: Database, world: World, *, kind: ChargeKind, amount: str, reason: str) -> None:
    waive_period(
        db,
        actor="desk",
        period_id=_period(db, world, kind),
        waived_on="2026-01-22",
        amount=amount,
        reason=reason,
    )


def test_the_reason_with_the_most_money_leads(db: Database, world: World) -> None:
    _waive(db, world, kind=ChargeKind.DEMURRAGE, amount="12.00", reason="goodwill")
    _waive(db, world, kind=ChargeKind.DETENTION, amount="3.00", reason="rate keyed wrong")
    payload = waiver_reasons(db)
    assert payload["count"] == 2
    assert payload["waivers"] == 2
    assert payload["amount"] == "15.00"
    lead = payload["reasons"][0]
    assert lead["reason"] == "goodwill"
    assert lead["amount"] == "12.00"
    assert lead["share"] == 80.0


def test_one_reason_twice_is_one_line_with_its_average(db: Database, world: World) -> None:
    _waive(db, world, kind=ChargeKind.DEMURRAGE, amount="6.00", reason="goodwill")
    _waive(db, world, kind=ChargeKind.DETENTION, amount="2.00", reason="goodwill")
    payload = waiver_reasons(db)
    assert payload["count"] == 1
    assert payload["reasons"][0]["waivers"] == 2
    assert payload["reasons"][0]["average"] == "4.00"
    assert payload["reasons"][0]["periods"] == 2
