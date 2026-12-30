"""A promise that keeps moving is a customer who learned that asking works."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.promise_extensions import promise_extensions
from demurly.domain.promises import extend_promise, promise_payment
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database


def _promise(db: Database, world: World, *, promised_on: str = "2026-02-05") -> int:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    invoice = create_invoice(
        db, actor="desk", customer_code=world.customer, issued_on="2026-01-24"
    ).invoice
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=str(invoice["number"]),
        promised_on=promised_on,
        amount="10.00",
    )
    return int(promise["id"])


def test_an_extension_is_counted_with_who_moved_it(db: Database, world: World) -> None:
    promise_id = _promise(db, world)
    extend_promise(
        db, actor="credit-control", promise_id=promise_id, to="2026-02-12", reason="payday"
    )
    payload = promise_extensions(db)
    assert payload["count"] == 1
    entry = payload["promises"][0]
    assert entry["extensions"] == 1
    assert entry["first_from"] == "2026-02-05"
    assert entry["last_to"] == "2026-02-12"
    assert entry["actors"] == ["credit-control"]
    assert entry["state"] == "open"


def test_the_same_promise_moved_twice_is_one_row(db: Database, world: World) -> None:
    """Three extensions are one finding about one promise, not three rows."""
    promise_id = _promise(db, world)
    extend_promise(
        db, actor="credit-control", promise_id=promise_id, to="2026-02-12", reason="payday"
    )
    extend_promise(db, actor="supervisor", promise_id=promise_id, to="2026-02-19", reason="payroll")
    payload = promise_extensions(db, min_extensions=2)
    assert payload["count"] == 1
    entry = payload["promises"][0]
    assert entry["extensions"] == 2
    assert sorted(entry["actors"]) == ["credit-control", "supervisor"]
    assert entry["last_to"] == "2026-02-19"
    assert payload["repeated"] == 1


def test_the_floor_hides_the_promises_that_moved_once(db: Database, world: World) -> None:
    promise_id = _promise(db, world)
    extend_promise(
        db, actor="credit-control", promise_id=promise_id, to="2026-02-12", reason="payday"
    )
    assert promise_extensions(db, min_extensions=2)["count"] == 0


def test_the_account_view_counts_the_moves(db: Database, world: World) -> None:
    promise_id = _promise(db, world)
    extend_promise(
        db, actor="credit-control", promise_id=promise_id, to="2026-02-12", reason="payday"
    )
    payload = promise_extensions(db)
    assert payload["by_customer"][0]["customer"] == world.customer
    assert payload["by_customer"][0]["moves"] == 1


def test_the_moves_are_read_month_by_month(db: Database, world: World) -> None:
    """A month of moved dates stands against the ones that held first time."""
    promise_id = _promise(db, world)
    extend_promise(
        db, actor="credit-control", promise_id=promise_id, to="2026-02-12", reason="payday"
    )
    payload = promise_extensions(db)
    month = payload["by_month"][0]
    assert month["promises"] == 1
    assert month["moves"] == 1
    assert main(["--db", str(db.path), "report", "promise-extensions", "--by-month"]) == 0
