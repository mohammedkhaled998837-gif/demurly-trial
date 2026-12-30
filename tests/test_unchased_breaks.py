"""A promise that broke after no calls is a desk that waited."""

from __future__ import annotations

from contextlib import closing

import pytest

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.promise_chases import chase_promise
from demurly.domain.promises import break_promise, promise_payment
from demurly.domain.unchased_breaks import unchased_breaks
from demurly.specs.enums import ChargeKind, ChaseChannel
from demurly.store.db import Database


def _number(db: Database, world: World) -> str:
    ship(db, world)
    compute_period(
        db,
        actor="desk",
        container_number=world.container,
        booking_code=world.booking,
        kind=ChargeKind.DEMURRAGE,
    )
    created = create_invoice(db, actor="desk", customer_code=world.customer, issued_on="2026-01-24")
    return str(created.invoice["number"])


def _broken(db: Database, world: World) -> int:
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=_number(db, world),
        promised_on="2026-02-05",
        amount="10.00",
    )
    break_promise(
        db,
        actor="credit-control",
        promise_id=int(promise["id"]),
        broken_on="2026-02-09",
        reason="waiting on the shipper",
    )
    return int(promise["id"])


def test_a_break_nobody_chased_is_named(db: Database, world: World) -> None:
    _broken(db, world)
    payload = unchased_breaks(db, as_of="2026-02-20")
    assert payload["count"] == 1
    entry = payload["breaks"][0]
    assert entry["customer"] == world.customer
    assert entry["days_late"] == 4
    assert entry["waited_days"] == 11
    assert payload["amount"] == "10.00"


def test_reused_object_id_still_seeds_each_ledger(
    db: Database, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Simulate Python reusing a released fixture's address without relying on test order."""
    monkeypatch.setitem(globals(), "id", lambda _: 1)
    with closing(Database.create(db.path.with_name("second.db"))) as other:
        db.connection.backup(other.connection)
        for ledger in (db, other):
            _broken(ledger, world)
            # One unchased promise per ledger, 1 x 10.00 = 10.00.
            assert unchased_breaks(ledger, as_of="2026-02-20")["amount"] == "10.00"


def test_a_chased_break_is_somebody_else_s_problem(db: Database, world: World) -> None:
    """A break after a call is a customer who could not pay, not a silent desk."""
    promise = promise_payment(
        db,
        actor="credit-control",
        invoice_number=_number(db, world),
        promised_on="2026-02-05",
        amount="10.00",
    )
    promise_id = int(promise["id"])
    chase_promise(
        db,
        actor="credit-control",
        promise_id=promise_id,
        chased_on="2026-02-06",
        channel=ChaseChannel.CALL,
    )
    break_promise(
        db,
        actor="credit-control",
        promise_id=promise_id,
        broken_on="2026-02-09",
        reason="waiting on the shipper",
    )
    assert unchased_breaks(db, as_of="2026-02-20")["count"] == 0


def test_the_unchased_breaks_are_read_month_by_month(db: Database, world: World) -> None:
    """A month of silence stands against the ones the desk worked."""
    _broken(db, world)
    payload = unchased_breaks(db, as_of="2026-02-20")
    month = payload["by_month"][0]
    assert month["month"] == "2026-02"
    assert month["promises"] == 1
    assert (
        main(
            [
                "--db",
                str(db.path),
                "report",
                "unchased-breaks",
                "--as-of",
                "2026-02-20",
                "--by-month",
            ]
        )
        == 0
    )
