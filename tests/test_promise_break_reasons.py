"""The same sentence twenty times is a story the desk keeps accepting."""

from __future__ import annotations

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.promise_break_reasons import promise_break_reasons
from demurly.domain.promises import break_promise, promise_payment
from demurly.specs.enums import ChargeKind
from demurly.store.db import Database
from demurly.store.query import fetch_all

_SHIPPED: set[str] = set()


def _broken(db: Database, world: World, *, reason: str = "waiting on the shipper") -> int:
    if str(db.path) not in _SHIPPED:
        ship(db, world)
        compute_period(
            db,
            actor="desk",
            container_number=world.container,
            booking_code=world.booking,
            kind=ChargeKind.DEMURRAGE,
        )
        create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
        _SHIPPED.add(str(db.path))
    invoice = fetch_all(db.connection, "SELECT number FROM invoices ORDER BY id", {})[0]
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=str(invoice["number"]),
        promised_on="2026-02-05",
        amount="10.00",
    )
    break_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        broken_on="2026-02-06",
        reason=reason,
    )
    return int(promise["id"])


def test_a_break_is_counted_with_its_reason(db: Database, world: World) -> None:
    _broken(db, world)
    payload = promise_break_reasons(db)
    assert payload["count"] == 1
    entry = payload["reasons"][0]
    assert entry["reason"] == "waiting on the shipper"
    assert entry["promises"] == 1
    assert entry["amount"] == "10.00"


def test_the_same_reason_twice_is_one_finding(db: Database, world: World) -> None:
    """Two promises broken on the same sentence are one argument, not two."""
    _broken(db, world, reason="Waiting on the shipper")
    _broken(db, world, reason="waiting on the shipper ")
    payload = promise_break_reasons(db)
    assert len(payload["reasons"]) == 1
    assert payload["reasons"][0]["promises"] == 2


def test_the_account_view_counts_what_broke(db: Database, world: World) -> None:
    _broken(db, world)
    payload = promise_break_reasons(db)
    assert payload["by_customer"][0]["customer"] == world.customer
    assert payload["by_customer"][0]["broken"] == 1


def test_the_breaks_are_read_month_by_month(db: Database, world: World) -> None:
    """A bad month should stand against the ones the desk kept."""
    _broken(db, world)
    payload = promise_break_reasons(db)
    month = payload["by_month"][0]
    assert month["month"] == "2026-02"
    assert month["promises"] == 1
    assert month["amount"] == "10.00"
    assert main(["--db", str(db.path), "report", "promise-breaks", "--by-month"]) == 0
