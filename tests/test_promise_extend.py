"""Moving a promise to a later day, without losing that it moved."""

from __future__ import annotations

import pytest

from conftest import World, ship
from demurly.cli.main import main
from demurly.domain.invoices import create_invoice
from demurly.domain.period_admin import compute_period
from demurly.domain.promises import break_promise, extend_promise, promise_payment
from demurly.specs.enums import ChargeKind
from demurly.specs.errors import DemurlyError, ErrorCode
from demurly.store.db import Database


def _promise(db: Database, world: World, *, promised_on: str = "2026-02-10") -> int:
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


def test_a_promise_moves_and_the_move_is_kept(db: Database, world: World) -> None:
    """The most common thing a controller does is agree to "until Friday"."""
    promise_id = _promise(db, world)
    moved = extend_promise(
        db,
        actor="credit-control",
        promise_id=promise_id,
        to="2026-02-20",
        reason="asked for a week",
    )
    assert moved["promised_on"] == "2026-02-20"
    assert "asked for a week" in str(moved["note"])


def test_a_promise_cannot_move_earlier(db: Database, world: World) -> None:
    """A promise that can quietly come forward is a promise nobody has to keep."""
    promise_id = _promise(db, world)
    with pytest.raises(DemurlyError) as refusal:
        extend_promise(
            db, actor="credit-control", promise_id=promise_id, to="2026-02-01", reason="asked"
        )
    assert refusal.value.code == ErrorCode.INVALID_VALUE


def test_a_broken_promise_does_not_move(db: Database, world: World) -> None:
    promise_id = _promise(db, world)
    break_promise(
        db,
        actor="credit-control",
        promise_id=promise_id,
        broken_on="2026-02-15",
        reason="gone quiet",
    )
    with pytest.raises(DemurlyError):
        extend_promise(
            db, actor="credit-control", promise_id=promise_id, to="2026-03-01", reason="asked"
        )


def test_the_move_reaches_the_parser(db: Database, world: World) -> None:
    promise_id = _promise(db, world)
    assert (
        main(
            [
                "--db",
                str(db.path),
                "promise",
                "extend",
                "--id",
                str(promise_id),
                "--to",
                "2026-02-20",
                "--reason",
                "asked for a week",
                "--actor",
                "credit-control",
            ]
        )
        == 0
    )
