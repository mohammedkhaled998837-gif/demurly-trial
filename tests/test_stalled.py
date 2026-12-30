"""Part-paid invoices that took some money and then stopped."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.invoices import create_invoice
from demurly.domain.payments import record_payment
from demurly.domain.period_admin import compute_period
from demurly.domain.stalled import stalled_invoices
from demurly.specs.enums import ChargeKind, PaymentMethod
from demurly.store.db import Database


def _part_paid(db: Database, world: World, *, on: str = "2026-02-05") -> None:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on=on,
        amount="10.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference=f"REF-ST-{on}",
    )


def test_a_part_paid_invoice_with_silence_is_stalled(db: Database, world: World) -> None:
    """It is not overdue enough to chase and not paid enough to ignore."""
    _part_paid(db, world)
    payload = stalled_invoices(db, as_of="2026-05-10")
    assert payload["count"] == 1
    invoice = payload["invoices"][0]
    assert invoice["owed_cents"] == 2000
    assert invoice["last_paid_on"] == "2026-02-05"
    assert invoice["quiet_days"] > 60


def test_recent_money_keeps_it_off_the_list(db: Database, world: World) -> None:
    _part_paid(db, world)
    assert stalled_invoices(db, as_of="2026-02-20")["count"] == 0


def test_an_invoice_nobody_paid_is_a_different_problem(db: Database, world: World) -> None:
    """Mixing the two hides both, so an unpaid invoice stays on the ageing report."""
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    assert stalled_invoices(db, as_of="2026-05-10")["count"] == 0


def test_the_amount_floor_drops_the_small_ones(db: Database, world: World) -> None:
    _part_paid(db, world)
    assert stalled_invoices(db, as_of="2026-05-10", min_amount_cents=5000)["count"] == 0


def test_the_stalled_bills_can_be_read_by_the_month_they_were_issued(
    db: Database, world: World
) -> None:
    """A month whose bills all stalled is a month the desk stopped following up."""
    _part_paid(db, world)
    payload = stalled_invoices(db, as_of="2026-05-10")
    month = payload["by_month"][0]
    assert month["month"] == "2026-01"
    assert month["invoices"] == 1


def test_the_quiet_money_is_read_per_trade(db: Database, world: World) -> None:
    """A trade where invoices go quiet is a trade the desk should price differently."""
    from demurly.domain.stalled import stalled_invoices

    _part_paid(db, world)
    payload = stalled_invoices(db, as_of="2026-06-10", quiet_days=30)
    assert payload["by_segment"], "the segment rollup should carry the stalled money"
    assert payload["by_segment"][0]["invoices"] == payload["count"]
    assert main(["--db", str(db.path), "report", "stalled", "--by-segment"]) == 0
