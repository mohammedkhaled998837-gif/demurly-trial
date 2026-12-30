"""A dispute that sits open is money nobody can bill."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.dispute_decision_lag import dispute_decision_lag
from demurly.domain.disputes import decide_dispute, open_dispute
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind, DisputeStatus
from demurly.store.db import Database

_SHIPPED: set[str] = set()
_PERIOD: dict[int, int] = {}


def _period(db: Database, world: World) -> int:
    if str(db.path) not in _SHIPPED:
        ship(db, world)
        _SHIPPED.add(str(db.path))
    if str(db.path) not in _PERIOD:
        computed = compute_period(
            db,
            actor="desk",
            container_number=world.container,
            booking_code=world.booking,
            kind=ChargeKind.DEMURRAGE,
        )
        _PERIOD[str(db.path)] = int(computed["id"])
    return _PERIOD[str(db.path)]


def _decided(db: Database, world: World, *, decided_on: str) -> None:
    opened = open_dispute(
        db,
        actor="customer service",
        period_id=_period(db, world),
        opened_on="2026-01-26",
        reason="free days",
    )
    decide_dispute(
        db,
        actor="manager",
        dispute_id=int(opened["id"]),
        decision=DisputeStatus.REJECTED,
        decided_on=decided_on,
        note="the clock ran",
    )


def test_a_decided_dispute_carries_the_days_it_took(db: Database, world: World) -> None:
    _decided(db, world, decided_on="2026-02-05")
    payload = dispute_decision_lag(db)
    assert payload["count"] == 1
    assert payload["decided"] == 1
    entry = payload["deciders"][0]
    assert entry["decider"] == "manager"
    assert entry["average_days"] == 10.0
    assert entry["longest_days"] == 10
    assert payload["open_disputes"] == 0


def test_an_open_dispute_is_counted_apart(db: Database, world: World) -> None:
    open_dispute(
        db,
        actor="customer service",
        period_id=_period(db, world),
        opened_on="2026-01-26",
        reason="free days",
    )
    payload = dispute_decision_lag(db)
    assert payload["decided"] == 0
    assert payload["open_disputes"] == 1
    assert payload["oldest_open_days"] >= 0
