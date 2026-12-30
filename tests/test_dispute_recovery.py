"""What came back from the bills customers argued about."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.dispute_recovery import dispute_recovery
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


def _dispute(db: Database, world: World, *, reason: str = "free days") -> int:
    opened = open_dispute(
        db,
        actor="customer service",
        period_id=_period(db, world),
        opened_on="2026-01-26",
        reason=reason,
    )
    return int(opened["id"])


def test_an_open_dispute_is_argued_money_with_nothing_given_up(db: Database, world: World) -> None:
    _dispute(db, world)
    payload = dispute_recovery(db)
    assert payload["count"] == 1
    assert payload["disputes"] == 1
    assert payload["waived"] == "0.00"
    assert payload["held"] == payload["argued"]
    entry = payload["statuses"][0]
    assert entry["status"] == "open"
    assert entry["waived_share"] == 0.0


def test_an_upheld_dispute_with_a_waiver_shows_the_waiver(db: Database, world: World) -> None:
    dispute_id = _dispute(db, world)
    decide_dispute(
        db,
        actor="manager",
        dispute_id=dispute_id,
        decision=DisputeStatus.UPHELD,
        decided_on="2026-02-02",
        waiver="5.00",
        note="free days keyed wrong",
    )
    payload = dispute_recovery(db)
    entry = payload["statuses"][0]
    assert entry["status"] == "upheld"
    assert entry["waived"] == "5.00"
    assert entry["waived_share"] > 0
    assert int(payload["held_cents"]) == int(payload["argued_cents"]) - 500
