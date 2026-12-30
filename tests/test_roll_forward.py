"""The receivables bridge between two month ends."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.invoice_adjustments import write_off_invoice
from demurly.domain.invoices import create_invoice
from demurly.domain.payments import record_payment
from demurly.domain.period_admin import compute_period
from demurly.domain.roll_forward import roll_forward
from demurly.specs.enums import ChargeKind, PaymentMethod
from demurly.store.db import Database


def _bill(db: Database, world: World, *, issued_on: str = "2026-01-24") -> dict:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    return create_invoice(
        db, actor="desk", customer_code=world.customer, issued_on=issued_on
    ).invoice


def test_a_month_carries_what_moved_through_it(db: Database, world: World) -> None:
    _bill(db, world)
    record_payment(
        db,
        actor="cashier",
        customer_code=world.customer,
        received_on="2026-02-05",
        amount="10.00",
        method=PaymentMethod.BANK_TRANSFER,
        reference="REF-RF1",
    )
    payload = roll_forward(db, as_of="2026-02-28", months=3)
    january = next(row for row in payload["months"] if row["month"] == "2026-01")
    february = next(row for row in payload["months"] if row["month"] == "2026-02")
    assert january["billed_cents"] == 3000
    assert january["closing_cents"] == 3000
    assert february["opening_cents"] == 3000
    assert february["collected_cents"] == 1000
    assert february["closing_cents"] == 2000


def test_the_bridge_ties_to_the_ledger(db: Database, world: World) -> None:
    """A roll-forward that hides its own gap is worse than none."""
    _bill(db, world)
    payload = roll_forward(db, as_of="2026-03-31", months=4)
    assert payload["ties"] is True
    assert payload["difference_cents"] == 0


def test_what_was_given_up_is_a_movement_of_its_own(db: Database, world: World) -> None:
    invoice = _bill(db, world)
    write_off_invoice(
        db,
        actor="credit-control",
        number=str(invoice["number"]),
        written_on="2026-02-10",
        amount="10.00",
        reason="uncollectible",
    )
    payload = roll_forward(db, as_of="2026-02-28", months=3)
    february = next(row for row in payload["months"] if row["month"] == "2026-02")
    assert february["given_up_cents"] == 1000
    assert february["closing_cents"] == 2000


def test_the_bridge_answers_for_one_account(db: Database, world: World) -> None:
    _bill(db, world)
    payload = roll_forward(db, as_of="2026-02-28", months=3, customer_code=world.customer)
    assert payload["closing_cents"] == 3000
    assert payload["customer"] == world.customer
