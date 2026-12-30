"""An account at ninety per cent is one invoice from a refused bill."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.invoices import create_invoice
from demurly.domain.limit_changes import change_limit
from demurly.domain.limit_headroom import limit_headroom
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _billed(db: Database, world: World) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")


def test_an_account_with_no_limit_is_not_on_the_list(db: Database, world: World) -> None:
    _billed(db, world)
    assert limit_headroom(db)["count"] == 0


def test_the_room_left_is_counted_against_the_limit(db: Database, world: World) -> None:
    _billed(db, world)
    change_limit(
        db, actor="credit-control", customer_code=world.customer, amount="100.00", reason="agreed"
    )
    payload = limit_headroom(db)
    assert payload["count"] == 1
    entry = payload["accounts"][0]
    assert entry["limit"] == "100.00"
    assert entry["outstanding"] == "30.00"
    assert entry["headroom"] == "70.00"
    assert entry["used_share"] == 30.0
    assert entry["over_limit"] is False


def test_a_tight_account_is_counted_as_tight(db: Database, world: World) -> None:
    _billed(db, world)
    change_limit(
        db, actor="credit-control", customer_code=world.customer, amount="32.00", reason="agreed"
    )
    payload = limit_headroom(db)
    assert payload["tight"] == 1
    assert payload["accounts"][0]["used_share"] == 93.8
