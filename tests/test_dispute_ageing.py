"""An argument nobody is answering is money the desk cannot bill."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.dispute_ageing import open_dispute_ageing
from demurly.domain.disputes import open_dispute
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _disputed(db: Database, world: World, *, opened_on: str = "2026-01-21") -> int:
    ship(db, world)
    period = compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    dispute = open_dispute(
        db,
        actor="desk",
        period_id=int(period["id"]),
        opened_on=opened_on,
        reason="carrier delay in releasing the delivery order",
    )
    return int(dispute["id"])


def test_an_open_dispute_carries_the_days_it_has_stood(db: Database, world: World) -> None:
    _disputed(db, world)
    payload = open_dispute_ageing(db, as_of="2026-01-31")
    assert payload["count"] == 1
    entry = payload["disputes"][0]
    assert entry["days_open"] == 10
    assert entry["band"] == "8-30"
    assert payload["amount"] == entry["amount"]


def test_the_bands_follow_the_ageing_buckets(db: Database, world: World) -> None:
    _disputed(db, world)
    payload = open_dispute_ageing(db, as_of="2026-04-30")
    bands = {row["band"]: row["disputes"] for row in payload["bands"]}
    assert bands["60+"] == 1
    assert bands["0-7"] == 0
    assert payload["oldest_days"] == 99


def test_the_account_view_names_the_oldest_argument(db: Database, world: World) -> None:
    _disputed(db, world)
    payload = open_dispute_ageing(db, as_of="2026-01-31")
    assert payload["by_customer"][0]["customer"] == world.customer
    assert payload["by_customer"][0]["oldest_days"] == 10


def test_the_open_arguments_are_read_by_the_month_opened(db: Database, world: World) -> None:
    """A month of slow answers should show against the months that were kept up."""
    _disputed(db, world)
    payload = open_dispute_ageing(db, as_of="2026-01-31")
    month = payload["by_month"][0]
    assert month["month"] == "2026-01"
    assert month["disputes"] == 1
    assert month["oldest_days"] == 10
    assert (
        main(
            [
                "--db",
                str(db.path),
                "report",
                "dispute-ageing",
                "--as-of",
                "2026-01-31",
                "--by-month",
            ]
        )
        == 0
    )
