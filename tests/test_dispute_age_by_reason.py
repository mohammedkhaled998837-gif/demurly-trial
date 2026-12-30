"""A reason whose arguments stay open twice as long is one nobody can decide."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.dispute_age_by_reason import dispute_age_by_reason
from demurly.domain.disputes import open_dispute
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database

_SHIPPED: set[str] = set()
_PERIOD: dict[int, int] = {}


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


def _open(
    db: Database,
    world: World,
    *,
    reason: str,
    on: str = "2026-01-26",
    kind: ChargeKind = ChargeKind.DEMURRAGE,
) -> None:
    open_dispute(
        db,
        actor="customer service",
        period_id=_period(db, world, kind),
        opened_on=on,
        reason=reason,
    )


def test_the_age_is_counted_to_the_day_asked_about(db: Database, world: World) -> None:
    _open(db, world, reason="free days")
    payload = dispute_age_by_reason(db, as_of="2026-02-05")
    assert payload["count"] == 1
    assert payload["disputes"] == 1
    entry = payload["reasons"][0]
    assert entry["reason"] == "free days"
    assert entry["oldest_days"] == 10
    assert entry["average_days"] == 10.0
    assert payload["as_of"] == "2026-02-05"


def test_the_reason_open_longest_leads(db: Database, world: World) -> None:
    _open(db, world, reason="free days", on="2026-01-10")
    _open(db, world, reason="rate keyed wrong", on="2026-01-30", kind=ChargeKind.DETENTION)
    payload = dispute_age_by_reason(db, as_of="2026-02-05")
    assert payload["count"] == 2
    assert payload["reasons"][0]["reason"] == "free days"
    assert payload["reasons"][0]["oldest_days"] == 26
