"""One reason carrying most of the arguments is a rule to change."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.dispute_reason_mix import dispute_reason_mix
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


def _dispute(db: Database, world: World, *, kind: ChargeKind, reason: str) -> None:
    open_dispute(
        db,
        actor="customer service",
        period_id=_period(db, world, kind),
        opened_on="2026-01-26",
        reason=reason,
    )


def test_the_reason_with_the_most_arguments_leads(db: Database, world: World) -> None:
    _dispute(db, world, kind=ChargeKind.DEMURRAGE, reason="free days")
    _dispute(db, world, kind=ChargeKind.DETENTION, reason="free days")
    payload = dispute_reason_mix(db)
    assert payload["count"] == 1
    assert payload["disputes"] == 2
    entry = payload["reasons"][0]
    assert entry["reason"] == "free days"
    assert entry["share"] == 100.0
    assert int(entry["argued_cents"]) > 0


def test_two_reasons_split_the_share(db: Database, world: World) -> None:
    _dispute(db, world, kind=ChargeKind.DEMURRAGE, reason="free days")
    _dispute(db, world, kind=ChargeKind.DETENTION, reason="rate keyed wrong")
    payload = dispute_reason_mix(db)
    assert payload["count"] == 2
    assert round(sum(row["share"] for row in payload["reasons"]), 1) == 100.0
