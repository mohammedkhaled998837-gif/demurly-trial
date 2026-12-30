"""Which clock earns: the billed money by charge kind."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.charge_mix import charge_mix
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _bill(db: Database, world: World, *, kind: ChargeKind = ChargeKind.DEMURRAGE) -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=kind,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")


def test_the_billed_money_splits_by_kind(db: Database, world: World) -> None:
    """Demurrage depends on the port; detention depends on the customer."""
    _bill(db, world)
    payload = charge_mix(db)
    assert payload["kinds"] == ["demurrage"]
    assert payload["by_kind"][0]["share"] == 100.0
    assert payload["months"][0]["demurrage_share"] == 100.0


def test_the_month_carries_the_total_and_the_share(db: Database, world: World) -> None:
    _bill(db, world)
    month = charge_mix(db)["months"][0]
    assert month["month"] == "2026-01"
    assert month["total_cents"] == 3000
    assert month["demurrage_cents"] == 3000


def test_a_window_starts_at_a_day(db: Database, world: World) -> None:
    _bill(db, world)
    assert charge_mix(db, since="2026-02-01")["months"] == []


def test_the_mix_is_read_per_trade(db: Database, world: World) -> None:
    """Each trade earns from a different clock, and the mix is where that shows."""
    _bill(db, world)
    payload = charge_mix(db)
    segment = payload["by_segment"][0]
    assert segment["total_cents"] == payload["total_cents"]
    assert segment["segment"]
    assert main(["--db", str(db.path), "report", "charge-mix", "--by-segment"]) == 0
