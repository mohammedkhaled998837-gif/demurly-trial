"""A date on the file is only as good as the call before it."""

from __future__ import annotations

from conftest import World, ship
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.promise_chases import chase_promise
from demurly.domain.promise_coverage import uncovered_promises
from demurly.domain.promises import promise_payment
from demurly.specs.enums import ChargeKind, ChaseChannel
from demurly.store.db import Database

_SHIPPED: set[str] = set()
_NUMBER: dict[str, str] = {}


def _number(db: Database, world: World) -> str:
    if str(db.path) not in _SHIPPED:
        ship(db, world)
        compute_period(
            db,
            actor="desk",
            container_number=world.container,
            booking_code=world.booking,
            kind=ChargeKind.DEMURRAGE,
        )
        created = create_invoice(
            db, actor="desk", customer_code=world.customer, issued_on="2026-01-24"
        )
        _SHIPPED.add(str(db.path))
        _NUMBER[str(db.path)] = str(created.invoice["number"])
    return _NUMBER[str(db.path)]


def _promise(db: Database, world: World, *, promised_on: str = "2026-02-05") -> int:
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=_number(db, world),
        promised_on=promised_on,
        amount="10.00",
    )
    return int(promise["id"])


def test_a_promise_due_soon_with_nothing_booked_is_listed(db: Database, world: World) -> None:
    _promise(db, world)
    payload = uncovered_promises(db, as_of="2026-02-01", days=7)
    assert payload["count"] == 1
    entry = payload["promises"][0]
    assert entry["days_left"] == 4
    assert entry["never_chased"] is True
    assert payload["amount"] == "10.00"


def test_a_promise_far_away_is_not_today_s_problem(db: Database, world: World) -> None:
    _promise(db, world, promised_on="2026-03-05")
    assert uncovered_promises(db, as_of="2026-02-01", days=7)["count"] == 0


def test_a_booked_call_takes_it_off_the_list(db: Database, world: World) -> None:
    """The date is covered when there is a chase with a next day on or after it."""
    promise_id = _promise(db, world)
    chase_promise(
        db,
        actor="credit-control",
        promise_id=promise_id,
        chased_on="2026-02-01",
        channel=ChaseChannel.CALL,
        next_on="2026-02-05",
    )
    assert uncovered_promises(db, as_of="2026-02-01", days=7)["count"] == 0
